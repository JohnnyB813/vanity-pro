"""Regenerate public-only endomorphism-v1 compatibility vectors (MIT).
Independent affine curve formulas over public constants; no wallet inputs.
Reference: bundled libsecp256k1 scalar_impl.h, pinned in optimization-provenance.
"""
import hashlib
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
PRIME = 2**256 - 2**32 - 977
BETA = int("7ae96a2b657c07106e64479eac3434e99cf0497512f58995c1396c28719501ee", 16)
GENERATOR = (
    int("79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798", 16),
    int("483ada7726a3c4655da4fbfc0e1108a8fd17b448a68554199c47d08ffb10d4b8", 16),
)
TRANSFORMS = ["identity", "endo1", "endo2", "negate", "negate-endo1", "negate-endo2"]

def add(a, b):
    if a is None:
        return b
    if b is None:
        return a
    x, y = a
    u, v = b
    if x == u and (y + v) % PRIME == 0:
        return None
    slope = (3*x*x * pow(2*y, -1, PRIME) if a == b else
             (v-y) * pow(u-x, -1, PRIME)) % PRIME
    out_x = (slope*slope-x-u) % PRIME
    return out_x, (slope*(x-out_x)-y) % PRIME

def compressed(point):
    x, y = point
    return bytes([2 + y % 2]) + x.to_bytes(32, "big")

def generate():
    vectors = []
    point = GENERATOR
    for offset in range(11):
        if offset in (0, 3, 10):
            for branch, transform in enumerate(TRANSFORMS):
                x, y = point
                x = x * pow(BETA, branch % 3, PRIME) % PRIME
                if branch >= 3:
                    y = (-y) % PRIME
                public = compressed((x, y))
                payload = hashlib.new("ripemd160", hashlib.sha256(public).digest()).digest()
                address = (payload + hashlib.sha256(payload).digest()[:4]).hex()
                vectors.append(dict(offset=f"{offset:064x}", transform=transform,
                                    public_key=public.hex(), address=address))
        point = add(point, GENERATOR)
    job = dict(schema=3, session_id="00000000-0000-0000-0000-000000000000",
               public_key=compressed(GENERATOR).hex(),
               pattern=dict(prefix="000", suffix="", profile=dict(chain="warthog", network="mainnet", address_type="account")),
               strategy="endomorphism-v1")
    raw = json.dumps(job, separators=(",", ":"))
    return dict(provenance=dict(method="Independent public affine field formulas and standard hashlib hashes; no private inputs",
                               generator="scripts/optimization_vectors.py", strategy="endomorphism-v1",
                               reference="licenses/optimization-provenance.json"),
                job=job, job_fingerprint=hashlib.sha256(raw.encode()).hexdigest(), vectors=vectors)

if __name__ == "__main__":
    target = ROOT / "tests/fixtures/optimization-v1.json"
    target.write_bytes((json.dumps(generate(), indent=2) + "\n").encode("utf-8"))
    print(target)
