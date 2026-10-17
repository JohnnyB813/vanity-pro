"""Regenerate public arithmetic fixtures with independent Python big integers.

The deterministic PRNG is deliberately for public field test data only. This is
not a wallet tool and must never be used to generate wallet secrets.
"""
import json
from pathlib import Path
import random

P = 2**256 - 2**32 - 977
boundaries = [0,1,2,3,P-1,P-2,P-3,2**32-1,2**32,2**32+1,
              2**64-1,2**128-1,2**128,2**224-1,2**255,2**256-2**32-978]
pairs = [(a,b) for a in boundaries for b in boundaries]
random_public = random.Random(0x76616E697479)
pairs += [(random_public.randrange(P),random_public.randrange(P)) for _ in range(256)]
cases = [{"a":f"{a:064x}","b":f"{b:064x}",
          "expected":[f"{n:064x}" for n in ((a+b)%P,(a-b)%P,(a*b)%P,pow(a,P-2,P))]}
         for a,b in pairs]
path = Path(__file__).resolve().parents[1]/"tests/data/field-vectors.json"
path.parent.mkdir(parents=True,exist_ok=True)
path.write_text(json.dumps({"reference":"Python arbitrary-precision modular arithmetic",
                            "modulus":f"{P:064x}","cases":cases},indent=2)+"\n")
known = [cases[i] for i in [0,1,16+4,4*16+4,5*16+4,7*16+8,14*16+15,15*16+15]]
(path.parents[2]/"assets/field-known.json").write_text(json.dumps({"cases":known},indent=2)+"\n")
print(f"Wrote {len(cases)} public finite-field vectors")
