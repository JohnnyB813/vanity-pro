"""Generate/check original MIT bounded-field code and public arithmetic vectors.

All inputs are synthetic public integers. The fixed SHA-256 sequence and public
PRNG below are test-data selection, never wallet entropy or scalar generation.
No project wallets, sessions, reports, downloaded code, or private inputs are read.
The generator depends only on Python's standard library.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/bounded-field.json"
KERNEL = ROOT / "kernels/field_bounded.cl"
B = 1 << 32
MASK = B - 1
FULL = 1 << 256
C = B + 977
P = FULL - C
PRODUCT_CORPUS_SHA256 = "50e5612405a3d216c41ca12254450b9dc4ecaad72b39fc9e4a66c7a5e3ceb13e"
REDUCTION_CORPUS_SHA256 = "35aee170d208da42be437b875342d2cf6c16223c77898e0f0bf452a8ded91827"


def require(value: bool, message: str) -> None:
    if not value:
        raise ValueError(message)


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, indent=2) + "\n").encode("utf-8")


def limbs(value: int, count: int = 8) -> list[int]:
    return [(value >> (32 * i)) & MASK for i in range(count)]


def integer(words: list[int]) -> int:
    return sum(value << (32 * i) for i, value in enumerate(words))


def bounded_reduction_model(words: list[int]) -> int:
    """Model the generated limb operations; Python modulo is the independent oracle."""
    require(len(words) == 16 and all(0 <= word < B for word in words), "invalid 512-bit words")
    out: list[int] = []
    carry = 0
    for i in range(8):
        total = words[i] + 977 * words[8 + i] + (words[7 + i] if i else 0) + carry
        require(total <= 979 * B - 1, "first-fold accumulator exceeded proof")
        out.append(total & MASK)
        carry = total >> 32
    high = words[15] + carry
    require(high <= C, "first-fold high value exceeded proof")
    total = out[0] + 977 * high
    out[0], carry = total & MASK, total >> 32
    total = out[1] + high + carry
    out[1], carry = total & MASK, total >> 32
    for i in range(2, 8):
        total = out[i] + carry
        out[i], carry = total & MASK, total >> 32
    require(carry <= 1, "second-fold carry exceeded one bit")
    high = carry
    total = out[0] + 977 * high
    out[0], carry = total & MASK, total >> 32
    total = out[1] + high + carry
    out[1], carry = total & MASK, total >> 32
    for i in range(2, 8):
        total = out[i] + carry
        out[i], carry = total & MASK, total >> 32
    require(carry == 0, "third fold overflowed")
    before = integer(out)
    top = out[2] & out[3] & out[4] & out[5] & out[6] & out[7]
    subtract = top == MASK and (out[1] == MASK or (out[1] == MASK - 1 and out[0] >= B - 977))
    require(subtract == (before >= P), "specialized canonical comparison mismatch")
    if subtract:
        total = out[0] + 977
        out[1] = (out[1] + 1 + (total >> 32)) & MASK
        out[0] = total & MASK
        out[2:] = [0] * 6
    result = integer(out)
    require(0 <= result < P, "noncanonical model result")
    require(result == integer(words) % P, "limb model differs from integer modulo")
    return result


def bounded_product_model(a: int, b: int) -> int:
    x, y = limbs(a), limbs(b)
    out = [0] * 16
    for i in range(8):
        carry = 0
        for j in range(8):
            total = x[i] * y[j] + out[i + j] + carry
            require(total <= (1 << 64) - 1, "schoolbook 64-bit accumulator overflow")
            out[i + j], carry = total & MASK, total >> 32
        require(out[i + 8] == 0, "schoolbook high-word overwrite")
        out[i + 8] = carry
    require(integer(out) == a * b, "limb product differs from integer product")
    return bounded_reduction_model(out)


def product_boundary_values() -> list[int]:
    points = {0, 1, 2, 3, C - 1, C, C + 1, P - 1, P - 2, P - 3, P // 2, P // 2 + 1}
    for bit in [1, 2, 30, 31, 32, 33, 62, 63, 64, 65, 94, 95, 96, 97,
                126, 127, 128, 129, 158, 159, 160, 161, 190, 191, 192, 193,
                222, 223, 224, 225, 254, 255]:
        for delta in [-1, 0, 1]:
            value = (1 << bit) + delta
            if 0 <= value < P:
                points.add(value)
            if 0 <= P - value < P:
                points.add(P - value)
    return sorted(points)


def public_value(index: int, which: int) -> int:
    material = f"Vanity Pro public field experiment v1/{index}/{which}".encode("ascii")
    return int.from_bytes(hashlib.sha256(material).digest(), "big") % P


def product_vectors() -> tuple[list[dict], dict]:
    points = product_boundary_values()
    counterparts = [0, 1, P - 1, P - 2, P // 2, C - 1, C, C + 1]
    pairs = [(a, b) for a in points for b in counterparts]
    pairs.extend((b, a) for a in points for b in counterparts)
    pairs.extend((public_value(i, 0), public_value(i, 1)) for i in range(512))
    pairs.extend([(P - 1, 1), (P - 1, 2), (P - 1, C), (P - 1, C + 1),
                  (P - 1, P - 1), (1 << 255, 1 << 255), (1, 0), (0, 1), (0, 0)])
    rows = []
    for a, b in dict.fromkeys(pairs):
        require(0 <= a < P and 0 <= b < P, "product fixture input is noncanonical")
        require(bounded_product_model(a, b) == (a * b) % P, "product model mismatch")
        rows.append({"a": f"{a:064x}", "b": f"{b:064x}", "expected": {
            "add": f"{(a + b) % P:064x}", "sub": f"{(a - b) % P:064x}",
            "mul": f"{(a * b) % P:064x}", "inverse": f"{(pow(a, -1, P) if a else 0):064x}"}})
    legacy = {"schema": 1, "scope": "synthetic public normalized field inputs only",
        "prime": f"{P:064x}", "reference": "Python unbounded integer modulo and modular inverse",
        "input_encoding": "a/b are big-endian 32-byte hex; field_probe inputs are eight little-endian uint32 limbs each",
        "field_probe_output_order": ["add", "sub", "mul", "inverse"], "vectors": rows}
    require(hashlib.sha256(json_bytes(legacy)).hexdigest() == PRODUCT_CORPUS_SHA256,
            "public product corpus differs from its pinned reference selection")
    require(len(rows) == 3585, "unexpected product count")
    return rows, {"boundary_values": len(points), "normalized_pairs": len(rows)}


def reduction_stages(value: int) -> dict:
    low, high = value & (FULL - 1), value >> 256
    first = low + C * high
    k = first >> 256
    second = (first & (FULL - 1)) + C * k
    carry = second >> 256
    third = (second & (FULL - 1)) + C * carry
    require(third < FULL, "reference third fold overflow")
    return {"first_fold_high": k, "second_fold_carry": carry, "canonical_subtraction": third >= P}


def reduction_vectors() -> tuple[list[dict], dict]:
    maximum = (1 << 512) - 1
    cases: dict[int, set[str]] = {}

    def add(value: int, tag: str) -> None:
        if 0 <= value <= maximum:
            cases.setdefault(value, set()).add(tag)

    low_values = [0, 1, 2, 976, 977, 978, B - 1, B, B + 1, C - 1, C, C + 1,
                  FULL - C - 1, FULL - C, FULL - C + 1, P - 2, P - 1, P, P + 1, FULL - 2, FULL - 1]
    high_values = [0, 1, 2, 977, B - 1, B, B + 1, C - 1, C, C + 1,
                   P - 2, P - 1, P, P + 1, FULL - 2, FULL - 1]
    for high in high_values:
        for low in low_values:
            add((high << 256) + low, "split-L-H-boundary")
    quotient_values = [0, 1, 2, 976, 977, B - 1, B, B + 1, C - 1, C, C + 1,
                       1 << 127, 1 << 128, P - 1, FULL - 2, FULL - 1]
    residues = [0, 1, 2, 976, 977, 978, B - 1, B, B + 1, C - 1, C, C + 1,
                P - C - 1, P - C, P - C + 1, P - 2, P - 1, P, P + 1]
    for quotient in quotient_values:
        for residue in residues:
            add(quotient * P + residue, "qP-plus-residue-boundary")
    for k in [1, 2, B - 2, B - 1, B, B + 1, B + 2, C - 1, C]:
        high = (k * FULL - 1) // C
        low = k * FULL - C * high
        for delta in [-2, -1, 0, 1, 2, 976, 977, 978]:
            if 0 <= high < FULL and 0 <= low + delta < FULL:
                add((high << 256) + low + delta, "first-fold-K-boundary")
    threshold = FULL - C * C + C
    for delta in [-C - 1, -C, -C + 1, -978, -977, -2, -1, 0, 1, 2, 977, 978, C - 1, C, C + 1]:
        add(((FULL - 1) << 256) + threshold + delta, "second-fold-carry-fence")
    for pos in range(16):
        for value in [1, 2, 0x7fffffff, 0x80000000, 0xfffffffe, 0xffffffff]:
            add(value << (32 * pos), "isolated-limb")
            add(maximum ^ (value << (32 * pos)), "all-high-limb-complement")
    for value in [0x55555555, 0xaaaaaaaa, 0xffff0000, 0x0000ffff, 0x80000000]:
        add(sum(value << (32 * i) for i in range(16)), "repeated-limb-pattern")
    for value in [0, 1, maximum - 1, maximum]:
        add(value, "absolute-boundary")
    public_random = random.Random(0x524544554345353132)
    for _ in range(1000):
        add(public_random.getrandbits(512), "independent-random512")
    rows = []
    for value, tags in sorted(cases.items()):
        require(bounded_reduction_model(limbs(value, 16)) == value % P, "adversarial reduction mismatch")
        rows.append({"input": f"{value:0128x}", "expected": f"{value % P:064x}",
                     "tags": sorted(tags), "stages": reduction_stages(value)})
    legacy = {"schema": 1, "scope": "synthetic public512-bit integers; not wallet/scalar material",
        "encoding": "fixed lowercase big-endian hex, convert to16 little-endian u32 limbs for the probe",
        "prime": f"{P:064x}", "count": len(rows), "cases": rows}
    require(hashlib.sha256(json_bytes(legacy)).hexdigest() == REDUCTION_CORPUS_SHA256,
            "public reduction corpus differs from its pinned reference selection")
    require(len(rows) == 1812, "unexpected reduction count")
    coverage = {"raw512_cases": len(rows),
        "first_fold_high_at_least_2pow32": sum(row["stages"]["first_fold_high"] >= B for row in rows),
        "second_fold_carry_cases": sum(row["stages"]["second_fold_carry"] != 0 for row in rows),
        "canonical_subtractions": sum(row["stages"]["canonical_subtraction"] for row in rows)}
    return rows, coverage


def reduction_source() -> list[str]:
    lines = ["    /* T=L+B^8*H -> L+(B+977)*H; each accumulator <979*B. */", "    ulong s;"]
    for i in range(8):
        term = f"(ulong)t{i}+977UL*(ulong)t{8+i}"
        if i:
            term += f"+(ulong)t{7+i}+(s>>32)"
        lines.append(f"    s={term};uint r{i}=(uint)s;")
    lines += ["    ulong high=(ulong)t15+(s>>32); /* high<=B+977, needs 33 bits. */",
              "    s=(ulong)r0+977UL*high;r0=(uint)s;",
              "    s=(ulong)r1+high+(s>>32);r1=(uint)s;"]
    for i in range(2, 8):
        lines.append(f"    s=(ulong)r{i}+(s>>32);r{i}=(uint)s;")
    lines += ["    high=s>>32; /* At most 1; folding it once cannot overflow256 bits. */",
              "    s=(ulong)r0+977UL*high;r0=(uint)s;",
              "    s=(ulong)r1+high+(s>>32);r1=(uint)s;"]
    for i in range(2, 8):
        lines.append(f"    s=(ulong)r{i}+(s>>32);r{i}=(uint)s;")
    lines += ["    /* r<2^256; subtract p at most once, using p's sparse boundary. */",
              "    if((r2&r3&r4&r5&r6&r7)==0xffffffffU &&",
              "       (r1==0xffffffffU || (r1==0xfffffffeU && r0>=0xfffffc2fU))) {",
              "        s=(ulong)r0+977UL;r0=(uint)s;",
              "        r1=(uint)((ulong)r1+1UL+(s>>32));",
              "        r2=0;r3=0;r4=0;r5=0;r6=0;r7=0;",
              "    }", "    fe result;"]
    lines += ["    " + "".join(f"result.v[{i}]=r{i};" for i in range(8)), "    return result;"]
    return lines


def kernel_source() -> bytes:
    lines = ["/* SPDX-License-Identifier: MIT",
        " * Copyright (c) 2026 vanity-pro contributors.",
        " * Original public-only radix arithmetic; no external implementation adapted.",
        " * Generated by scripts/bounded_field_vectors.py; check with --check.",
        " * Requires the existing fe typedef: eight little-endian numeric uint limbs.",
        " * B=2^32, p=B^8-B-977. Each schoolbook product step is at most",
        " * (B-1)^2+2*(B-1)=B^2-1, so ulong never overflows. The first sparse",
        " * fold has high<=B+977; the second has at most one high bit. If that",
        " * bit is 1, the remaining low value is <(B+977)^2, and one more fold",
        " * remains below B^8. The final value is <B^8, requiring at most one",
        " * subtraction of p. Shared reduction also serves raw 512-bit diagnostics.",
        " * No private scalar, entropy, wallet material, or runtime-indexed arrays.",
        " */", "#ifndef VANITY_FIELD_BOUNDED_CL", "#define VANITY_FIELD_BOUNDED_CL 1", "",
        "static inline fe bounded_reduce512("]
    for start in range(0, 16, 4):
        args = ",".join(f"uint t{i}" for i in range(start, start + 4))
        lines.append("    " + args + ("," if start < 12 else ") {"))
    lines += reduction_source() + ["}", "", "static inline fe mul_bounded_schoolbook(fe a,fe b) {"]
    lines += ["    uint " + ",".join(f"t{i}=0" for i in range(16)) + ";", "    ulong z;uint carry;"]
    for i in range(8):
        lines.append("    carry=0;")
        for j in range(8):
            lines += [f"    z=(ulong)a.v[{i}]*(ulong)b.v[{j}]+(ulong)t{i+j}+(ulong)carry;",
                      f"    t{i+j}=(uint)z;carry=(uint)(z>>32);"]
        lines.append(f"    t{i+8}=carry;")
    lines += ["    return bounded_reduce512(" + ",".join(f"t{i}" for i in range(16)) + ");", "}", "", "#endif"]
    return ("\n".join(lines) + "\n").encode("utf-8")


def fixture_bytes() -> bytes:
    products, product_coverage = product_vectors()
    reductions, reduction_coverage = reduction_vectors()
    result = {"schema": 1, "provenance": {
        "license": "MIT", "copyright": "2026 vanity-pro contributors",
        "generator": "scripts/bounded_field_vectors.py",
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "method": "Original radix arithmetic, Python arbitrary-precision modulo and modular inverse; all inputs synthetic public integers",
        "external_implementation_material": "none",
        "product_selection": "Sorted bit/prime boundaries against 8 counterparts in both orders, 512 fixed SHA-256 public pairs, and explicit carry cases; deduplicated preserving order",
        "product_public_sequence": "SHA256(ASCII('Vanity Pro public field experiment v1/{index}/{which}')) modulo p",
        "reduction_selection": "Split/quotient/limb boundaries, exact first/second-fold carry fences, and 1000 public 512-bit values from Python Random(0x524544554345353132).getrandbits(512)",
        "baseline_product_corpus_sha256": PRODUCT_CORPUS_SHA256,
        "baseline_reduction_corpus_sha256": REDUCTION_CORPUS_SHA256},
        "prime": f"{P:064x}",
        "input_encoding": "Fixed lowercase big-endian hex; reverse 32-bit limb order to obtain little-endian numeric uint limbs",
        "field_probe_output_order": ["add", "sub", "mul", "inverse"],
        "coverage": {**product_coverage, **reduction_coverage},
        "products": products, "reductions": reductions}
    return json_bytes(result)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify exact checked-in fixture and generated kernel without writing")
    args = parser.parse_args()
    outputs = {KERNEL: kernel_source(), FIXTURE: fixture_bytes()}
    for path, expected in outputs.items():
        if args.check:
            require(path.read_bytes() == expected, f"generated contents differ: {path.relative_to(ROOT)}")
        else:
            path.write_bytes(expected)
    print(json.dumps({"status": "checked" if args.check else "generated", "products": 3585, "reductions": 1812,
        "files": {str(path.relative_to(ROOT)): hashlib.sha256(data).hexdigest() for path, data in outputs.items()}}, indent=2))


if __name__ == "__main__":
    main()
