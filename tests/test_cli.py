#!/usr/bin/env python3
"""
CLI smoke tests: invoke assembler.py/disassembler.py as subprocesses the way
a user actually would, instead of only calling into the Assembler/
Disassembler classes directly. This is the only coverage of argparse wiring
(-o, --bootloader, --hex, --org) and the no-args example path.
"""

import os
import subprocess
import sys
import tempfile
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSEMBLER = os.path.join(ROOT_DIR, 'assembler.py')
DISASSEMBLER = os.path.join(ROOT_DIR, 'disassembler.py')
EXAMPLE_ASM = os.path.join(ROOT_DIR, 'examples', 'example.asm')


def run(*args):
    return subprocess.run(
        [sys.executable, *args],
        cwd=ROOT_DIR, capture_output=True, text=True, check=True,
    )


class TestAssemblerCli(unittest.TestCase):
    def test_no_input_assembles_builtin_example(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, 'out.bin')
            run(ASSEMBLER, '-o', out_path)
            self.assertTrue(os.path.exists(out_path))
            self.assertGreater(os.path.getsize(out_path), 0)

    def test_assembles_file_with_output_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, 'out.bin')
            run(ASSEMBLER, EXAMPLE_ASM, '-o', out_path)
            self.assertTrue(os.path.exists(out_path))

    def test_bootloader_flag_pads_to_512_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, 'boot.bin')
            run(ASSEMBLER, EXAMPLE_ASM, '-o', out_path, '--bootloader')
            with open(out_path, 'rb') as f:
                data = f.read()
            self.assertEqual(len(data), 512)
            self.assertEqual(data[-2:], b'\x55\xAA')

    def test_hex_flag_prints_dump(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, 'out.bin')
            result = run(ASSEMBLER, EXAMPLE_ASM, '-o', out_path, '--hex')
            self.assertRegex(result.stdout, r'[0-9A-Fa-f]{4}:')


class TestDisassemblerCli(unittest.TestCase):
    def test_disassembles_assembled_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            bin_path = os.path.join(tmp, 'out.bin')
            run(ASSEMBLER, EXAMPLE_ASM, '-o', bin_path)
            result = run(DISASSEMBLER, bin_path, '--org', '0x7C00')
            self.assertTrue(result.stdout.strip())


if __name__ == '__main__':
    unittest.main()
