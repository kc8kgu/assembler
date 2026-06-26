"""
Makes tests/ a package and puts the project root on sys.path once, so test
modules can `from assembler import Assembler` / `from disassembler import
Disassembler` without each repeating its own sys.path bootstrap.
"""

import os
import sys

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_THIS_DIR))
sys.path.insert(0, _THIS_DIR)
