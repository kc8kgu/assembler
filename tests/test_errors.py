#!/usr/bin/env python3
"""
Unit tests for assembler error paths: things that should raise rather than
silently producing wrong bytes. The golden-file harness in run_tests.py only
exercises valid programs, so these gaps weren't covered anywhere before.
"""

import unittest

from assembler import Assembler, AssemblerError


def assemble(src):
    asm = Assembler()
    asm.assemble(src)
    return asm.get_binary()


class TestErrors(unittest.TestCase):
    def assertRaisesAsm(self, src):
        with self.assertRaises(AssemblerError) as ctx:
            assemble(src)
        return ctx.exception

    def test_unknown_instruction(self):
        self.assertRaisesAsm("frobnicate ax")

    def test_unknown_register(self):
        self.assertRaisesAsm("mov zz, 1")

    def test_undefined_label_in_mov(self):
        self.assertRaisesAsm("mov ax, nosuchlabel")

    def test_undefined_label_in_jmp(self):
        self.assertRaisesAsm("jmp nosuchlabel")

    def test_int_operand_out_of_range(self):
        self.assertRaisesAsm("int 256")

    def test_jcc_offset_out_of_range(self):
        # je can only reach +-127 bytes; pad with enough nops to overflow that.
        filler = "\n".join("nop" for _ in range(200))
        src = f"je target\n{filler}\ntarget:\nhlt"
        self.assertRaisesAsm(src)

    def test_unsupported_memory_base(self):
        self.assertRaisesAsm("mov ax, [cx]")

    def test_bare_bp_without_displacement_is_rejected_by_real_x86_encoding(self):
        # [bp] alone (mod=00) isn't a valid encoding; our parser treats a
        # bare [bp] as [bp+0] automatically, so this should NOT raise.
        assemble("mov ax, [bp]")

    def test_mem_to_mem_mov_rejected(self):
        self.assertRaisesAsm("mov [bx], [si]")

    def test_mismatched_register_widths(self):
        self.assertRaisesAsm("mov al, ax")
        self.assertRaisesAsm("mov ax, al")

    def test_mov_wrong_operand_count(self):
        self.assertRaisesAsm("mov ax")
        self.assertRaisesAsm("mov ax, bx, cx")

    def test_shift_by_amount_other_than_one_rejected(self):
        self.assertRaisesAsm("shl ax, 2")

    def test_bootloader_too_large(self):
        asm = Assembler()
        asm.assemble("\n".join("nop" for _ in range(511)))
        with self.assertRaises(ValueError):
            asm.get_bootloader_binary()

    def test_bootloader_pads_to_512_bytes_with_signature(self):
        asm = Assembler()
        asm.assemble("mov ax, 1\nhlt")
        bootloader = asm.get_bootloader_binary()
        self.assertEqual(len(bootloader), 512)
        self.assertEqual(bootloader[-2:], bytes([0x55, 0xAA]))
        self.assertEqual(bootloader[:len(asm.get_binary())], asm.get_binary())

    def test_error_message_includes_line_number(self):
        exc = self.assertRaisesAsm("mov ax, 1\nmov bx, 2\nmov cx, zz")
        self.assertIn("line 3", str(exc))

    def test_alu_wrong_operand_count(self):
        for mnemonic in ('add', 'sub', 'and', 'or', 'xor', 'cmp'):
            with self.subTest(mnemonic=mnemonic):
                self.assertRaisesAsm(f"{mnemonic} ax")
                self.assertRaisesAsm(f"{mnemonic} ax, bx, cx")

    def test_inc_dec_wrong_operand_count(self):
        for mnemonic in ('inc', 'dec'):
            with self.subTest(mnemonic=mnemonic):
                self.assertRaisesAsm(f"{mnemonic}")
                self.assertRaisesAsm(f"{mnemonic} ax, bx")

    def test_push_pop_wrong_operand_count(self):
        for mnemonic in ('push', 'pop'):
            with self.subTest(mnemonic=mnemonic):
                self.assertRaisesAsm(f"{mnemonic}")
                self.assertRaisesAsm(f"{mnemonic} ax, bx")

    def test_push_pop_reject_8bit_register(self):
        # PUSH/POP only support 16-bit registers (CLAUDE.md); parse_register
        # looks `al` up in REGS16 and fails, since `al` is only in REGS8.
        self.assertRaisesAsm("push al")
        self.assertRaisesAsm("pop al")

    def test_shift_wrong_operand_count(self):
        self.assertRaisesAsm("shl ax")
        self.assertRaisesAsm("shl ax, 1, 1")

    def test_shift_amount_must_be_numeric(self):
        self.assertRaisesAsm("shl ax, two")

    def test_ret_nop_hlt_take_no_operands(self):
        for mnemonic in ('ret', 'nop', 'hlt'):
            with self.subTest(mnemonic=mnemonic):
                self.assertRaisesAsm(f"{mnemonic} ax")

    def test_jmp_call_loop_wrong_operand_count(self):
        for mnemonic in ('jmp', 'call', 'loop', 'je', 'jne'):
            with self.subTest(mnemonic=mnemonic):
                self.assertRaisesAsm(f"{mnemonic}")
                self.assertRaisesAsm(f"{mnemonic} a, b")

    def test_int_wrong_operand_count(self):
        self.assertRaisesAsm("int")
        self.assertRaisesAsm("int 1, 2")

    def test_int_operand_must_be_numeric(self):
        self.assertRaisesAsm("int notanumber")

    def test_org_operand_must_be_numeric(self):
        self.assertRaisesAsm("org notanumber")

    def test_db_non_numeric_non_string_operand_raises_assembler_error(self):
        # Previously this raised a bare ValueError with no line-number
        # context, since assemble_db calls parse_number() directly rather
        # than resolve_immediate(). parse_number() now wraps its failure in
        # self.error(), so this is an AssemblerError like every other
        # malformed-operand case.
        self.assertRaisesAsm('db nosuchlabel')

    def test_db_requires_at_least_one_operand(self):
        self.assertRaisesAsm('db')


if __name__ == '__main__':
    unittest.main()
