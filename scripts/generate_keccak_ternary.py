#!/usr/bin/env python3
"""Reproduce Vanity Pro's NVIDIA OpenCL Ethereum Keccak helper.

Original implementation under MIT. Mathematical references:
https://keccak.team/keccak_specs_summary.html
https://keccak.team/files/Keccak-implementation-3.2.pdf (v3.2)
https://docs.nvidia.com/cuda/parallel-thread-execution/index.html (lop3, shf)

No foreign implementation was copied or translated. This generator uses only
Python's standard library. It writes one source file and no generated reports.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import re

MASK32 = (1 << 32) - 1
MASK64 = (1 << 64) - 1
# Lane index is x + 5*y. Constants are mathematical Keccak-f[1600] parameters.
ROTATIONS = (
    0, 1, 62, 28, 27, 36, 44, 6, 55, 20, 3, 10, 43, 25, 39,
    41, 45, 15, 21, 8, 18, 2, 61, 56, 14,
)
ROUND_CONSTANTS = (
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A,
    0x8000000080008000, 0x000000000000808B, 0x0000000080000001,
    0x8000000080008081, 0x8000000000008009, 0x000000000000008A,
    0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
    0x8000000000008003, 0x8000000000008002, 0x8000000000000080,
    0x000000000000800A, 0x800000008000000A, 0x8000000080008081,
    0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
)
HEADER = """/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 Vanity Pro contributors.
 *
 * Original generated implementation; no foreign implementation code adapted.
 * Mathematical references: Keccak Team specifications summary and implementation
 * overview v3.2, https://keccak.team/keccak_specs_summary.html and
 * https://keccak.team/files/Keccak-implementation-3.2.pdf .
 * Instruction semantics: NVIDIA PTX ISA, lop3.b32 and shf.l.wrap.b32,
 * https://docs.nvidia.com/cuda/parallel-thread-execution/index.html .
 *
 * NVIDIA-only OpenCL extension: the host must qualify the device/compiler and
 * preserve the portable fallback. Inputs and all device state are public.
 * Include after keccak_tuned.cl, which defines ethhash. This helper executes all
 * 24 Keccak-f[1600] rounds with Ethereum padding; only output lanes 1..3 are
 * valid. It is not a replacement for the general sha3_keccakf entry point.
 * The caller supplies x||y in numeric little-endian lanes, lane 8 equal to 1,
 * and zero remaining lanes. The final padding bit in lane 16 is applied here.
 * Regenerate/check with scripts/generate_keccak_ternary.py [--check].
 */
"""
ENTRY = "sha3_keccakf_ternary_address"


def make_source() -> str:
    """Emit the qualified schedule without changing its instruction ordering."""
    lines = [HEADER.rstrip(),
        'uint ec_xor3(uint a,uint b,uint c){uint r;asm("lop3.b32 %0,%1,%2,%3,0x96;":"=r"(r):"r"(a),"r"(b),"r"(c));return r;}',
        'uint ec_shf(uint a,uint b,uint n){uint r;asm("shf.l.wrap.b32 %0,%1,%2,%3;":"=r"(r):"r"(a),"r"(b),"r"(n));return r;}',
        'uint ec_rotlo(uint l,uint h,uint n){return n<32?ec_shf(h,l,n):ec_shf(l,h,n-32);}',
        'uint ec_rothi(uint l,uint h,uint n){return n<32?ec_shf(l,h,n):ec_shf(h,l,n-32);}',
        'uint ec_lut_d2(uint a,uint b,uint c){uint r;asm("lop3.b32 %0,%1,%2,%3,0xd2;":"=r"(r):"r"(a),"r"(b),"r"(c));return r;}',
    ]
    for half in (0, 1):
        constants = ",".join(f"0x{(r >> (32 * half)) & MASK32:x}U" for r in ROUND_CONSTANTS)
        lines.append(f'__constant uint rc_{"lh"[half]}[24]={{{constants}}};')
    lines += [f"void {ENTRY}(ethhash * const h){{", "h->q[16]^=0x8000000000000000UL;"]

    def lane(index: int, half: int) -> str:
        return f'{"lh"[half]}{index}'

    for index in range(25):
        for half in (0, 1):
            lines.append(f"uint {lane(index, half)}=(uint)(h->q[{index}]>>{32 * half});")
    temporaries = ([f"c{x}{z}" for x in range(5) for z in (0, 1)]
                   + [f"d{x}{z}" for x in range(5) for z in (0, 1)]
                   + ["t0", "t1", "u0", "u1"])
    lines.append("uint " + ",".join(temporaries) + ";")
    # The unused d names retain the measured source schedule; the compiler drops
    # them. Fused theta uses c parities and one rotated temporary lane only.

    def theta(partial: bool = False) -> list[str]:
        body = []
        for x in range(5):
            for z in (0, 1):
                v = [lane(x + 5 * y, z) for y in range(5)]
                body.append(f"c{x}{z}=ec_xor3(ec_xor3({v[0]},{v[1]},{v[2]}),{v[3]},{v[4]});")
        for x in range(5):
            for z in (0, 1):
                body.append(f't{z}=ec_rot{"lo" if z == 0 else "hi"}(c{(x + 1) % 5}0,c{(x + 1) % 5}1,1);')
            for y in range(5):
                index = x + 5 * y
                if partial and index not in (0, 6, 12, 18, 24):
                    continue
                for z in (0, 1):
                    name = lane(index, z)
                    body.append(f"{name}=ec_xor3({name},c{(x - 1) % 5}{z},t{z});")
        return body

    inverse_pi = {y + 5 * ((2 * x + 3 * y) % 5): x + 5 * y
                  for y in range(5) for x in range(5)}

    def rotated(index: int, half: int) -> str:
        return f'ec_rot{"lo" if half == 0 else "hi"}({lane(index, 0)},{lane(index, 1)},{ROTATIONS[index]})'

    def full_round(constants: tuple[str, str]) -> list[str]:
        body = theta() + ["t0=l1;", "t1=h1;"]
        current = 1
        while True:
            source = inverse_pi[current]
            if source == 1:
                for z in (0, 1):
                    body.append(f'{lane(current, z)}=ec_rot{"lo" if z == 0 else "hi"}(t0,t1,{ROTATIONS[1]});')
                break
            for z in (0, 1):
                body.append(f"{lane(current, z)}={rotated(source, z)};")
            current = source
        for y in range(5):
            for z in (0, 1):
                body += [f"t{z}={lane(5 * y, z)};", f"u{z}={lane(5 * y + 1, z)};"]
                for x in range(5):
                    index = 5 * y + x
                    name = lane(index, z)
                    b1 = lane(index + 1, z) if x < 4 else f"t{z}"
                    b2 = lane(index + 2, z) if x < 3 else f"t{z}" if x == 3 else f"u{z}"
                    body.append(f"{name}=ec_lut_d2({name},{b1},{b2});")
                    if x == 0 and y == 0:
                        body.append(f"{name}^={constants[z]};")
        return body

    # Peel the fixed-input first round, retain 22 central rounds, and compute
    # exactly the final-round lanes consumed by Ethereum's 20-byte address.
    lines += full_round((f"0x{ROUND_CONSTANTS[0] & MASK32:x}U", f"0x{ROUND_CONSTANTS[0] >> 32:x}U"))
    lines.append("for(uint round=1;round<23;round++){")
    lines += full_round(("rc_l[round]", "rc_h[round]"))
    lines.append("}")
    lines += theta(True)
    for x in range(5):
        for z in (0, 1):
            lines.append(f"const uint b{x}{z}={rotated(6 * x, z)};")
    for index in (1, 2, 3):
        for z in (0, 1):
            lines.append(f"const uint r{index}{z}=ec_lut_d2(b{index}{z},b{(index + 1) % 5}{z},b{(index + 2) % 5}{z});")
        lines.append(f"h->q[{index}]=(ulong)r{index}0|((ulong)r{index}1<<32);")
    lines.append("}")
    return "\n".join(lines) + "\n"


def rotate64(value: int, distance: int) -> int:
    distance %= 64
    return ((value << distance) | (value >> (64 - distance))) & MASK64 if distance else value


def reference_permutation(state: list[int]) -> list[int]:
    """Independent ordinary 64-bit array model of all 24 Keccak-f rounds."""
    a = list(state)
    for constant in ROUND_CONSTANTS:
        c = [a[x] ^ a[x + 5] ^ a[x + 10] ^ a[x + 15] ^ a[x + 20] for x in range(5)]
        d = [c[(x - 1) % 5] ^ rotate64(c[(x + 1) % 5], 1) for x in range(5)]
        b = [0] * 25
        for y in range(5):
            for x in range(5):
                b[y + 5 * ((2 * x + 3 * y) % 5)] = rotate64(a[x + 5 * y] ^ d[x], ROTATIONS[x + 5 * y])
        a = [b[x + 5 * y] ^ ((~b[(x + 1) % 5 + 5 * y]) & b[(x + 2) % 5 + 5 * y])
             for y in range(5) for x in range(5)]
        a[0] ^= constant
    return a


def ptx_lop3(a: int, b: int, c: int, truth_table: int) -> int:
    """PTX truth-table semantics, deliberately independent of Chi's formula."""
    result = 0
    for index in range(8):
        if (truth_table >> index) & 1:
            result |= ((a if index & 4 else ~a)
                       & (b if index & 2 else ~b)
                       & (c if index & 1 else ~c))
    return result & MASK32


def ptx_funnel(a: int, b: int, shift: int) -> int:
    shift &= 31
    return ((b << shift) | (a >> (32 - shift))) & MASK32 if shift else b


def rotate_halves(low: int, high: int, shift: int) -> tuple[int, int]:
    if shift < 32:
        return ptx_funnel(high, low, shift), ptx_funnel(low, high, shift)
    return ptx_funnel(low, high, shift - 32), ptx_funnel(high, low, shift - 32)


def emitted_interpreter(source: str):
    """Interpret actual emitted assignments, not a second generator algorithm.

    Only the generator's own trusted string is translated. No project input or
    downloaded code is evaluated by this checker.
    """
    environment = {
        "ec_xor3": lambda a, b, c: ptx_lop3(a, b, c, 0x96),
        "ec_lut_d2": lambda a, b, c: ptx_lop3(a, b, c, 0xD2),
        "ec_rotlo": lambda low, high, shift: rotate_halves(low, high, shift)[0],
        "ec_rothi": lambda low, high, shift: rotate_halves(low, high, shift)[1],
        "rc_l": [value & MASK32 for value in ROUND_CONSTANTS],
        "rc_h": [value >> 32 for value in ROUND_CONSTANTS],
        "MASK32": MASK32, "MASK64": MASK64,
    }
    body = source.split(f"void {ENTRY}(ethhash * const h){{", 1)[1]
    lines = ["def run(h):"]
    depth = 1
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        if line == "}":
            depth -= 1
            continue
        if line == "for(uint round=1;round<23;round++){":
            lines.append("    " * depth + "for round in range(1,23):")
            depth += 1
            continue
        line = line.rstrip(";").replace("h->q", "h")
        line = re.sub(r"\b(?:const )?(?:uint|ulong)\s+", "", line)
        if "=" not in line:
            continue
        line = re.sub(r"\((?:uint|ulong)\)", "", line)
        line = re.sub(r"(0x[0-9a-f]+|\b\d+)(?:UL|U)\b", r"\1", line)
        match = re.match(r"([\w\[\]]+)\s*[\^|&]?=", line)
        if match is None:
            raise ValueError("Unsupported generated assignment")
        target = match.group(1)
        lines.append("    " * depth + line)
        lines.append("    " * depth + target + " &= " + ("MASK64" if target.startswith("h[") else "MASK32"))
    if depth != 0:
        raise ValueError("Unbalanced generated function")
    lines.append("    return h")
    exec("\n".join(lines), environment)
    return environment["run"]


def self_test(source: str) -> dict[str, int | bool]:
    rng = random.Random(0x75003)
    for a in (0, 1):
        for b in (0, 1):
            for c in (0, 1):
                if (ptx_lop3(a, b, c, 0x96) & 1) != (a ^ b ^ c):
                    raise ValueError("XOR3 truth table mismatch")
                if (ptx_lop3(a, b, c, 0xD2) & 1) != (a ^ ((1 ^ b) & c)):
                    raise ValueError("Chi truth table mismatch")
    for shift in range(64):
        for bit in range(64):
            value = 1 << bit
            lo, hi = rotate_halves(value & MASK32, value >> 32, shift)
            if (lo | (hi << 32)) != rotate64(value, shift):
                raise ValueError("Funnel rotation mismatch")
    run = emitted_interpreter(source)
    for case in range(256):
        state = [rng.getrandbits(64) for _ in range(25)]
        expected_input = list(state)
        expected_input[16] ^= 1 << 63
        expected = reference_permutation(expected_input)
        actual = run(list(state))
        if actual[1:4] != expected[1:4]:
            raise ValueError(f"Emitted-program state mismatch {case}")
    # Public synthetic vectors checked independently with PyCryptodome Keccak.
    vectors = (
        (bytes(64), "3f17f1962b36e491b30a40b2405849e597ba5fb5"),
        (bytes.fromhex(
            "79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798"
            "483ada7726a3c4655da4fbfc0e1108a8fd17b448a68554199c47d08ffb10d4b8"),
         "7e5f4552091a69125d5dfcb7b8c2659029395bdf"),
    )
    for message, expected_hex in vectors:
        state = [int.from_bytes(message[8 * i:8 * i + 8], "little") for i in range(8)] + [1] + [0] * 16
        actual = run(state)
        address = b"".join(actual[i].to_bytes(8, "little") for i in (1, 2, 3))[4:]
        if address.hex() != expected_hex:
            raise ValueError("Independent public address vector mismatch")
    return {"passed": True, "arbitrary_states": 256, "single_bit_rotations": 4096,
            "truth_table_inputs": 16, "independent_public_vectors": len(vectors)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="Check the saved kernel without writing it")
    modes.add_argument("--self-test", action="store_true", help="Run CPU semantic checks without writing files")
    args = parser.parse_args()
    source = make_source()
    checks = self_test(source)
    target = Path(__file__).resolve().parents[1] / "kernels" / "keccak_ternary.cl"
    if args.check:
        if target.read_bytes() != source.encode("utf-8"):
            raise ValueError("Saved kernel differs from the reproducible generator output")
    elif not args.self_test:
        target.write_bytes(source.encode("utf-8"))
    print(json.dumps({"path": str(target), "sha256": hashlib.sha256(source.encode()).hexdigest(),
                      "mode": "check" if args.check else "self-test" if args.self_test else "write",
                      "cpu_semantics": checks}))


if __name__ == "__main__":
    main()
