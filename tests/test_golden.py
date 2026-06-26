#!/usr/bin/env python3
"""
unittest wrapper around the golden-file checks in run_tests.py, so
`python -m unittest discover` alone (e.g. from an IDE test runner) exercises
them too. run_tests.py remains the entry point for regenerating golden files
via --update; this module only reuses its assemble_file()/path constants.
"""

import os
import unittest

from run_tests import EXAMPLES_DIR, EXPECTED_DIR, assemble_file


class TestGoldenFiles(unittest.TestCase):
    def test_examples_match_golden_files(self):
        asm_files = sorted(f for f in os.listdir(EXAMPLES_DIR) if f.endswith('.asm'))
        self.assertTrue(asm_files, f"No .asm files found in {EXAMPLES_DIR}")

        for asm_file in asm_files:
            with self.subTest(asm_file=asm_file):
                name = os.path.splitext(asm_file)[0]
                asm_path = os.path.join(EXAMPLES_DIR, asm_file)
                expected_path = os.path.join(EXPECTED_DIR, f"{name}.bin")

                actual = assemble_file(asm_path)

                self.assertTrue(
                    os.path.exists(expected_path),
                    f"No golden file at {expected_path} (run tests/run_tests.py --update to create it)",
                )
                with open(expected_path, 'rb') as f:
                    expected = f.read()

                self.assertEqual(
                    actual, expected,
                    f"{asm_file}: output differs from golden file\n"
                    f"expected ({len(expected)} bytes): {expected.hex()}\n"
                    f"actual   ({len(actual)} bytes): {actual.hex()}",
                )


if __name__ == '__main__':
    unittest.main()
