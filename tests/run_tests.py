#!/usr/bin/env python3
"""
Test harness: assembles every .asm file in examples/, writes the binaries to
outputs/, and compares each one byte-for-byte against the golden binary in
tests/expected/.

Run with --update to (re)generate the golden files from the current
assembler output, e.g. after an intentional behavior change.
"""

import os
import sys

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(THIS_DIR)
EXAMPLES_DIR = os.path.join(ROOT_DIR, 'examples')
OUTPUTS_DIR = os.path.join(THIS_DIR, 'outputs')
EXPECTED_DIR = os.path.join(THIS_DIR, 'expected')

sys.path.insert(0, ROOT_DIR)
from assembler import Assembler


def assemble_file(asm_path):
    with open(asm_path, 'r') as f:
        source = f.read()
    asm = Assembler()
    asm.assemble(source)
    return asm.get_binary()


def main():
    update = '--update' in sys.argv[1:]

    os.makedirs(OUTPUTS_DIR, exist_ok=True)
    os.makedirs(EXPECTED_DIR, exist_ok=True)

    asm_files = sorted(f for f in os.listdir(EXAMPLES_DIR) if f.endswith('.asm'))
    if not asm_files:
        print(f"No .asm files found in {EXAMPLES_DIR}")
        return 1

    failures = []
    for asm_file in asm_files:
        name = os.path.splitext(asm_file)[0]
        asm_path = os.path.join(EXAMPLES_DIR, asm_file)
        output_path = os.path.join(OUTPUTS_DIR, f"{name}.bin")
        expected_path = os.path.join(EXPECTED_DIR, f"{name}.bin")

        try:
            actual = assemble_file(asm_path)
        except Exception as e:
            print(f"ERROR  {asm_file}: failed to assemble: {e}")
            failures.append(asm_file)
            continue

        with open(output_path, 'wb') as f:
            f.write(actual)

        if update:
            with open(expected_path, 'wb') as f:
                f.write(actual)
            print(f"UPDATED {asm_file} -> {os.path.relpath(expected_path, ROOT_DIR)}")
            continue

        if not os.path.exists(expected_path):
            print(f"MISSING {asm_file}: no golden file at {os.path.relpath(expected_path, ROOT_DIR)} (run with --update to create it)")
            failures.append(asm_file)
            continue

        with open(expected_path, 'rb') as f:
            expected = f.read()

        if actual == expected:
            print(f"PASS   {asm_file}")
        else:
            print(f"FAIL   {asm_file}: output differs from golden file")
            print(f"         expected ({len(expected)} bytes): {expected.hex()}")
            print(f"         actual   ({len(actual)} bytes): {actual.hex()}")
            failures.append(asm_file)

    if update:
        return 0

    print()
    if failures:
        print(f"{len(failures)}/{len(asm_files)} test(s) failed: {', '.join(failures)}")
        return 1

    print(f"All {len(asm_files)} test(s) passed.")
    return 0


if __name__ == '__main__':
    sys.exit(main())
