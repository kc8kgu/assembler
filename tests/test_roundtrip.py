#!/usr/bin/env python3
"""
Round-trip test: assemble a program, disassemble the result, reassemble the
disassembly, and check the bytes match. This catches encoder/decoder drift
directly (e.g. a new instruction added to the assembler but not the
disassembler, or a ModRM mod/rm decoded into the wrong mnemonic) without
needing a hand-maintained golden file for every new feature.

Scope note: this intentionally uses a code-only program. The disassembler
has no notion of code/data sections (nothing in the binary format marks
where a `db` block starts), so bytes that happen to belong to string/byte
data can be mis-decoded as instructions if they follow code in the same
file - see test_db_data_following_code_is_a_known_limitation below. That's
an inherent limitation of a flat, unannotated binary format, not something
a per-instruction round trip can paper over.
"""

import unittest

from assembler import Assembler
from disassembler import Disassembler

ORG = 0x7C00

CODE_ONLY_PROGRAM = """
org 0x7C00
COUNT equ 3

start:
    mov ax, 0x1234
    mov bx, ax
    mov cl, 0x05
    mov dl, cl
    mov si, 0x7C99
    mov al, [si]
    mov [si], al
    mov [bx+4], ax
    mov [bp+2], bx
    mov [di+1], ax
    mov ax, [si-1]

    add ax, bx
    add ax, COUNT
    sub al, cl
    and ax, [si]
    or  al, 0x0F
    xor bx, bx
    cmp ax, 0x1234
    cmp al, cl

    inc ax
    dec bl
    push ax
    pop bx
    shl ax, 1
    shr al, 1

    int 0x10
    nop

print_loop:
    cmp al, 0
    je done
    inc si
    jmp print_loop

done:
    call sub1
    loop print_loop
    hlt

sub1:
    ret
"""


class TestRoundTrip(unittest.TestCase):
    def assemble(self, src):
        asm = Assembler()
        asm.assemble(src)
        return asm.get_binary()

    def test_assemble_disassemble_reassemble_matches(self):
        original = self.assemble(CODE_ONLY_PROGRAM)

        disasm = Disassembler(original, org=ORG, show_addr=False)
        reconstructed_src = disasm.disassemble()

        reassembled = self.assemble(reconstructed_src)

        self.assertEqual(
            original, reassembled,
            f"Round trip mismatch.\nOriginal:  {original.hex()}\n"
            f"Reassembled: {reassembled.hex()}\nDisassembly:\n{reconstructed_src}"
        )

    def test_every_decoded_line_is_either_valid_asm_or_a_comment(self):
        original = self.assemble(CODE_ONLY_PROGRAM)
        disasm = Disassembler(original, org=ORG, show_addr=False)
        for line in disasm.disassemble().splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith(';'):
                continue
            self.assertNotIn(
                'unsupported', stripped,
                f"Disassembler hit an unsupported ModRM form: {stripped!r}"
            )
            self.assertNotIn(
                'truncated', stripped,
                f"Disassembler hit a truncated instruction: {stripped!r}"
            )

    def test_db_data_following_code_does_not_crash_the_disassembler(self):
        """
        `db` bytes placed after code in the same file can be mis-decoded as
        instructions, since the binary format carries no code/data
        boundary - see the module docstring. This isn't fixable without
        adding section metadata, so this test only checks that decoding
        such a file completes without raising; it does not assert a
        byte-exact round trip.
        """
        src = CODE_ONLY_PROGRAM + '\nmsg:\n    db "Hi!", 0\n'
        original = self.assemble(src)
        disasm = Disassembler(original, org=ORG, show_addr=False)
        disasm.disassemble()  # must not raise


if __name__ == '__main__':
    unittest.main()
