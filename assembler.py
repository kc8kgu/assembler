#!/usr/bin/env python3
"""
x86-16 real mode assembler.
Supports: MOV, ADD, SUB, AND, OR, XOR, CMP (reg/imm/[bx]/[si]/[di]/[bp+disp]),
INC, DEC, PUSH, POP, SHL, SHR, INT, JMP, JE/JNE, LOOP, CALL, RET, NOP, HLT,
ORG, EQU, DB, and labels.
Output: flat binary suitable for QEMU bootloader testing.

Simplifying choices (deliberate, to keep a two-pass design tractable):
- Memory displacements are always encoded as 16-bit (ModRM mod=10), never
  the shorter 8-bit form mod=01, even when the value would fit in a byte.
  This makes instruction *size* depend only on source syntax (is there a
  "+"/"-" in the operand?) and never on a resolved value, which is what
  lets first_pass() compute label addresses without already knowing them.
- ALU ops (ADD/SUB/AND/OR/XOR/CMP) follow MOV's lead: an immediate written
  to a memory destination is always treated as 16-bit (no [byte]/[word]
  size override syntax).
"""

import re
import sys
from typing import Any, Optional, Tuple, TypedDict

from opcodes import (
    ALU_OPS, MEM_BASES, MEM_BASES_NO_DISP,
    OPC_ALU_RM16_IMM16, OPC_ALU_RM8_IMM8, OPC_CALL_REL16, OPC_DEC16_BASE,
    OPC_HLT, OPC_INC16_BASE, OPC_INCDEC_RM8, OPC_INT, OPC_JE, OPC_JMP_REL16,
    OPC_JNE, OPC_LOOP, OPC_MOV_R16_RM16, OPC_MOV_R8_RM8,
    OPC_MOV_R16_IMM16_BASE, OPC_MOV_R8_IMM8_BASE, OPC_MOV_RM16_IMM16,
    OPC_MOV_RM16_R16, OPC_MOV_RM8_R8, OPC_NOP, OPC_POP_BASE, OPC_PUSH_BASE,
    OPC_RET, OPC_SHIFT_RM16, OPC_SHIFT_RM8, REGS16, REGS8, SHIFT_OPS,
)


class MemOperand(TypedDict):
    base: str
    sign: Optional[str]
    disp_text: Optional[str]


class AssemblerError(ValueError):
    """A ValueError that also carries the source line number, when known."""

    def __init__(self, message, line_no=None):
        self.line_no = line_no
        if line_no is not None:
            message = f"line {line_no}: {message}"
        super().__init__(message)


class Assembler:
    def __init__(self):
        self.code = []
        self.pc = 0  # Program counter / current offset
        self.org = 0  # Origin address (ORG directive)
        self.labels = {}  # label name -> resolved address
        self.equs = {}  # EQU name -> resolved integer value
        self.line_no = 0  # current source line, for error messages

    def parse_register(self, reg_str):
        """Parse a 16-bit register name to its encoding."""
        reg = reg_str.strip().lower()
        if reg not in REGS16:
            raise self.error(f"Unknown register: {reg_str}")
        return REGS16[reg]

    def is_register(self, name):
        return name.strip().lower() in REGS16

    def is_register8(self, name):
        return name.strip().lower() in REGS8

    def parse_register8(self, reg_str):
        """Parse an 8-bit register name to its ModRM code."""
        reg = reg_str.strip().lower()
        if reg not in REGS8:
            raise self.error(f"Unknown 8-bit register: {reg_str}")
        return REGS8[reg]

    def operand_kind(self, s) -> Tuple[str, Any]:
        """Classify an operand: ('mem', dict) / ('reg8', code) / ('reg16', code) / ('other', text)."""
        mem = self.parse_mem_operand(s)
        if mem:
            return ('mem', mem)
        if self.is_register8(s):
            return ('reg8', self.parse_register8(s))
        if self.is_register(s):
            return ('reg16', self.parse_register(s))
        return ('other', s.strip())

    MEM_RE = re.compile(r'^\[\s*(\w+)\s*(?:([+-])\s*([^\]\s]+)\s*)?\]$')

    def parse_mem_operand(self, s) -> Optional[MemOperand]:
        """Match a '[reg]' or '[reg+disp]' memory operand."""
        m = self.MEM_RE.match(s.strip())
        if not m:
            return None
        base, sign, disp_text = m.groups()
        return {'base': base, 'sign': sign, 'disp_text': disp_text}

    def mem_mod_rm(self, mem: MemOperand):
        """(mod, rm, has_disp) for a memory operand. Pure syntax check: never
        resolves the displacement value, so it's safe to call during the
        size-only first pass."""
        base = mem['base'].strip().lower()
        if base not in MEM_BASES:
            raise self.error(
                f"Unsupported memory base register: [{mem['base']}] "
                f"(only [bx], [si], [di], [bp] are supported)"
            )
        has_disp = mem['sign'] is not None or base == 'bp'
        if not has_disp and base not in MEM_BASES_NO_DISP:
            raise self.error(f"[{base}] requires a displacement, e.g. [{base}+0]")
        mod = 0b10 if has_disp else 0b00
        return mod, MEM_BASES[base], has_disp

    def mem_extra_bytes(self, mem: MemOperand):
        """Bytes of displacement a memory operand needs, beyond opcode+ModRM."""
        _, _, has_disp = self.mem_mod_rm(mem)
        return 2 if has_disp else 0

    def mem_disp_value(self, mem: MemOperand):
        if mem['sign'] is None:
            return 0
        val = self.resolve_immediate(mem['disp_text'])
        return -val if mem['sign'] == '-' else val

    def emit_modrm_mem(self, reg_field, mem: MemOperand):
        mod, rm, has_disp = self.mem_mod_rm(mem)
        self.emit_byte((mod << 6) | (reg_field << 3) | rm)
        if has_disp:
            self.emit_word(self.mem_disp_value(mem))

    def split_label(self, line):
        """Split a leading 'name:' label off a line. Returns (label_or_None, rest)."""
        m = re.match(r'^(\w+):\s*(.*)$', line)
        if m:
            return m.group(1), m.group(2)
        return None, line

    def parse_number(self, num_str):
        """Parse hex (0xFF) or decimal number."""
        num_str = num_str.strip()
        try:
            if num_str.lower().startswith('0x'):
                return int(num_str, 16)
            return int(num_str)
        except ValueError:
            raise self.error(f"Invalid numeric literal: {num_str}")

    def emit_byte(self, b):
        """Emit a single byte."""
        self.code.append(b & 0xFF)
        self.pc += 1

    def emit_word(self, w):
        """Emit a 16-bit word (little-endian)."""
        self.code.append(w & 0xFF)
        self.code.append((w >> 8) & 0xFF)
        self.pc += 2

    def error(self, message):
        return AssemblerError(message, self.line_no or None)

    def resolve_immediate(self, s):
        """Parse a numeric literal, or look it up as an EQU constant or label."""
        s = s.strip()
        try:
            return self.parse_number(s)
        except ValueError:
            if s in self.equs:
                return self.equs[s]
            if s in self.labels:
                return self.labels[s]
            raise self.error(f"Unknown register, undefined label/constant, or invalid immediate: {s}")

    def assemble_mov(self, parts):
        """
        MOV instructions (16-bit):
        - mov reg16, imm16:  B8 + reg, then imm16 (little-endian)
        - mov reg16, reg16:  8B /r (mov r16, r/m16)
        - mov reg16, mem:    8B /r
        - mov mem, reg16:    89 /r
        - mov mem, imm16:    C7 /0, then imm16

        MOV instructions (8-bit):
        - mov reg8, imm8:  B0 + reg, then imm8
        - mov reg8, reg8:  8A /r (mov r8, r/m8)
        - mov reg8, mem:   8A /r
        - mov mem, reg8:   88 /r
        """
        if len(parts) != 3:
            raise self.error(f"MOV requires 2 operands, got {len(parts)-1}")

        dst = parts[1].strip()
        src = parts[2].strip()

        dst_kind, dst_val = self.operand_kind(dst)
        src_kind, src_val = self.operand_kind(src)

        if dst_kind == 'mem' and src_kind == 'mem':
            raise self.error("MOV cannot have both operands in memory")

        if dst_kind == 'mem':
            if src_kind == 'reg8':
                self.emit_byte(OPC_MOV_RM8_R8)
                self.emit_modrm_mem(src_val, dst_val)
            elif src_kind == 'reg16':
                self.emit_byte(OPC_MOV_RM16_R16)
                self.emit_modrm_mem(src_val, dst_val)
            else:
                imm = self.resolve_immediate(src_val)
                self.emit_byte(OPC_MOV_RM16_IMM16)
                self.emit_modrm_mem(0, dst_val)
                self.emit_word(imm)
            return

        if dst_kind == 'reg8':
            if src_kind == 'reg8':
                self.emit_byte(OPC_MOV_R8_RM8)
                self.emit_byte(0xC0 | (dst_val << 3) | src_val)
            elif src_kind == 'mem':
                self.emit_byte(OPC_MOV_R8_RM8)
                self.emit_modrm_mem(dst_val, src_val)
            elif src_kind == 'other':
                imm = self.resolve_immediate(src_val)
                self.emit_byte(OPC_MOV_R8_IMM8_BASE | dst_val)
                self.emit_byte(imm & 0xFF)
            else:
                raise self.error(f"Cannot MOV 16-bit register '{src}' into 8-bit register '{dst}'")
            return

        if dst_kind == 'reg16':
            if src_kind == 'reg16':
                self.emit_byte(OPC_MOV_R16_RM16)
                self.emit_byte(0xC0 | (dst_val << 3) | src_val)
            elif src_kind == 'mem':
                self.emit_byte(OPC_MOV_R16_RM16)
                self.emit_modrm_mem(dst_val, src_val)
            elif src_kind == 'other':
                imm = self.resolve_immediate(src_val)
                self.emit_byte(OPC_MOV_R16_IMM16_BASE | dst_val)
                self.emit_word(imm)
            else:
                raise self.error(f"Cannot MOV 8-bit register '{src}' into 16-bit register '{dst}'")
            return

        raise self.error(f"Invalid MOV destination: {dst}")

    def assemble_alu(self, parts, mnemonic):
        """
        ADD/OR/AND/SUB/XOR/CMP, sharing one encoding family:
        - op reg, reg:  base+2 (8-bit) / base+3 (16-bit), ModRM mod=11
        - op reg, mem:  base+2 / base+3, ModRM mod=00/10
        - op mem, reg:  base+0 / base+1, ModRM mod=00/10
        - op reg, imm:  80 /reg_field ib (8-bit) / 81 /reg_field iw (16-bit)
        - op mem, imm:  81 /reg_field iw (mem destination is always 16-bit)
        """
        if len(parts) != 3:
            raise self.error(f"{mnemonic.upper()} requires 2 operands, got {len(parts)-1}")

        base = ALU_OPS[mnemonic]['base']
        reg_field = ALU_OPS[mnemonic]['reg_field']

        dst = parts[1].strip()
        src = parts[2].strip()
        dst_kind, dst_val = self.operand_kind(dst)
        src_kind, src_val = self.operand_kind(src)

        if dst_kind == 'mem' and src_kind == 'mem':
            raise self.error(f"{mnemonic.upper()} cannot have both operands in memory")

        if dst_kind == 'mem':
            if src_kind == 'reg8':
                self.emit_byte(base | 0)
                self.emit_modrm_mem(src_val, dst_val)
            elif src_kind == 'reg16':
                self.emit_byte(base | 1)
                self.emit_modrm_mem(src_val, dst_val)
            else:
                imm = self.resolve_immediate(src_val)
                self.emit_byte(OPC_ALU_RM16_IMM16)
                self.emit_modrm_mem(reg_field, dst_val)
                self.emit_word(imm)
            return

        if dst_kind == 'reg8':
            if src_kind == 'reg8':
                self.emit_byte(base | 2)
                self.emit_byte(0xC0 | (dst_val << 3) | src_val)
            elif src_kind == 'mem':
                self.emit_byte(base | 2)
                self.emit_modrm_mem(dst_val, src_val)
            elif src_kind == 'other':
                imm = self.resolve_immediate(src_val)
                self.emit_byte(OPC_ALU_RM8_IMM8)
                self.emit_byte(0xC0 | (reg_field << 3) | dst_val)
                self.emit_byte(imm & 0xFF)
            else:
                raise self.error(f"{mnemonic.upper()} {dst} (8-bit) against unsupported operand: {src}")
            return

        if dst_kind == 'reg16':
            if src_kind == 'reg16':
                self.emit_byte(base | 3)
                self.emit_byte(0xC0 | (dst_val << 3) | src_val)
            elif src_kind == 'mem':
                self.emit_byte(base | 3)
                self.emit_modrm_mem(dst_val, src_val)
            elif src_kind == 'other':
                imm = self.resolve_immediate(src_val)
                self.emit_byte(OPC_ALU_RM16_IMM16)
                self.emit_byte(0xC0 | (reg_field << 3) | dst_val)
                self.emit_word(imm)
            else:
                raise self.error(f"{mnemonic.upper()} {dst} (16-bit) against unsupported operand: {src}")
            return

        raise self.error(f"{mnemonic.upper()} requires a register or memory destination, got: {dst}")

    def assemble_int(self, parts):
        """INT imm8: CD imm8"""
        if len(parts) != 2:
            raise self.error(f"INT requires 1 operand, got {len(parts)-1}")

        imm = self.parse_number(parts[1].strip())
        if imm > 255:
            raise self.error(f"INT operand must be 0-255, got {imm}")

        self.emit_byte(OPC_INT)
        self.emit_byte(imm)

    def resolve_branch_target(self, target_str):
        target_str = target_str.strip()
        try:
            return self.parse_number(target_str)
        except ValueError:
            if target_str in self.equs:
                return self.equs[target_str]
            if target_str not in self.labels:
                raise self.error(f"Undefined label: {target_str}")
            return self.labels[target_str]

    def assemble_jmp(self, parts):
        """JMP rel16: E9 imm16 (relative offset, signed)."""
        if len(parts) != 2:
            raise self.error(f"JMP requires 1 operand, got {len(parts)-1}")

        target = self.resolve_branch_target(parts[1])
        # Relative offset = target - (current_pc + 3)
        # (PC advances after the 3-byte instruction)
        offset = target - (self.pc + 3)

        if offset < -32768 or offset > 32767:
            raise self.error(f"JMP offset out of range: {offset}")

        self.emit_byte(OPC_JMP_REL16)
        self.emit_word(offset & 0xFFFF)

    def assemble_call(self, parts):
        """CALL rel16: E8 imm16 (relative offset, signed)."""
        if len(parts) != 2:
            raise self.error(f"CALL requires 1 operand, got {len(parts)-1}")

        target = self.resolve_branch_target(parts[1])
        offset = target - (self.pc + 3)

        if offset < -32768 or offset > 32767:
            raise self.error(f"CALL offset out of range: {offset}")

        self.emit_byte(OPC_CALL_REL16)
        self.emit_word(offset & 0xFFFF)

    def assemble_jcc(self, parts, opcode, mnemonic):
        """Conditional jump / LOOP, rel8: opcode imm8 (signed, relative to next instruction)."""
        if len(parts) != 2:
            raise self.error(f"{mnemonic.upper()} requires 1 operand, got {len(parts)-1}")

        target = self.resolve_branch_target(parts[1])
        offset = target - (self.pc + 2)
        if offset < -128 or offset > 127:
            raise self.error(f"{mnemonic.upper()} offset out of range: {offset} (use JMP for longer jumps)")

        self.emit_byte(opcode)
        self.emit_byte(offset & 0xFF)

    def assemble_inc(self, parts):
        """INC reg16: 40+reg. INC reg8: FE /0 (ModRM mod=11, reg=000, rm=reg)"""
        if len(parts) != 2:
            raise self.error(f"INC requires 1 operand, got {len(parts)-1}")
        reg = parts[1].strip()
        if self.is_register8(reg):
            self.emit_byte(OPC_INCDEC_RM8)
            self.emit_byte(0xC0 | self.parse_register8(reg))
        else:
            self.emit_byte(OPC_INC16_BASE | self.parse_register(reg))

    def assemble_dec(self, parts):
        """DEC reg16: 48+reg. DEC reg8: FE /1 (ModRM mod=11, reg=001, rm=reg)"""
        if len(parts) != 2:
            raise self.error(f"DEC requires 1 operand, got {len(parts)-1}")
        reg = parts[1].strip()
        if self.is_register8(reg):
            self.emit_byte(OPC_INCDEC_RM8)
            self.emit_byte(0xC8 | self.parse_register8(reg))
        else:
            self.emit_byte(OPC_DEC16_BASE | self.parse_register(reg))

    def assemble_push(self, parts):
        """PUSH reg16: 50+reg"""
        if len(parts) != 2:
            raise self.error(f"PUSH requires 1 operand, got {len(parts)-1}")
        self.emit_byte(OPC_PUSH_BASE | self.parse_register(parts[1].strip()))

    def assemble_pop(self, parts):
        """POP reg16: 58+reg"""
        if len(parts) != 2:
            raise self.error(f"POP requires 1 operand, got {len(parts)-1}")
        self.emit_byte(OPC_POP_BASE | self.parse_register(parts[1].strip()))

    def assemble_shift(self, parts, mnemonic):
        """SHL/SHR reg, 1: D0/D1 /reg_field (only the shift-by-1 form is supported)."""
        if len(parts) != 3:
            raise self.error(f"{mnemonic.upper()} requires 2 operands (reg, 1), got {len(parts)-1}")
        reg = parts[1].strip()
        amount = parts[2].strip()
        if self.parse_number(amount) != 1:
            raise self.error(f"{mnemonic.upper()} only supports a shift amount of 1, got {amount}")

        reg_field = SHIFT_OPS[mnemonic]
        if self.is_register8(reg):
            self.emit_byte(OPC_SHIFT_RM8)
            self.emit_byte(0xC0 | (reg_field << 3) | self.parse_register8(reg))
        else:
            self.emit_byte(OPC_SHIFT_RM16)
            self.emit_byte(0xC0 | (reg_field << 3) | self.parse_register(reg))

    def assemble_ret(self, parts):
        """RET: C3"""
        if len(parts) != 1:
            raise self.error(f"RET takes no operands, got {len(parts)-1}")
        self.emit_byte(OPC_RET)

    def assemble_nop(self, parts):
        """NOP: 90"""
        if len(parts) != 1:
            raise self.error(f"NOP takes no operands, got {len(parts)-1}")
        self.emit_byte(OPC_NOP)

    def assemble_hlt(self, parts):
        """HLT: F4"""
        if len(parts) != 1:
            raise self.error(f"HLT takes no operands, got {len(parts)-1}")
        self.emit_byte(OPC_HLT)

    def assemble_org(self, parts):
        """ORG address: Set the origin (starting address). Affects relative jump calculations."""
        if len(parts) != 2:
            raise self.error(f"ORG requires 1 operand, got {len(parts)-1}")

        self.org = self.parse_number(parts[1].strip())
        self.pc = self.org

    def assemble_equ(self, name, value_text):
        """name EQU value: define a named integer constant."""
        self.equs[name] = self.resolve_immediate(value_text.strip())

    def split_db_operands(self, text):
        """Split a DB operand list on commas that are outside quoted strings."""
        parts = []
        current = ''
        quote_char = None
        for ch in text:
            if quote_char:
                current += ch
                if ch == quote_char:
                    quote_char = None
            elif ch in ('"', "'"):
                quote_char = ch
                current += ch
            elif ch == ',':
                parts.append(current)
                current = ''
            else:
                current += ch
        if current.strip():
            parts.append(current)
        return [p.strip() for p in parts if p.strip()]

    def is_string_literal(self, operand):
        return len(operand) >= 2 and operand[0] in ('"', "'") and operand[-1] == operand[0]

    def db_operand_size(self, operand):
        """Byte size of a single DB operand without resolving label values."""
        if self.is_string_literal(operand):
            return len(operand) - 2
        return 1

    def assemble_db(self, operand_text):
        """DB directive: emit bytes from string literals and/or numeric byte values."""
        operands = self.split_db_operands(operand_text)
        if not operands:
            raise self.error("DB requires at least one operand")

        for operand in operands:
            if self.is_string_literal(operand):
                for ch in operand[1:-1]:
                    self.emit_byte(ord(ch))
            else:
                self.emit_byte(self.parse_number(operand) & 0xFF)

    # Expected operand count per instruction, checked before any operand
    # parsing happens so malformed lines fail with a clear message during
    # the (label-resolving) first pass instead of an IndexError.
    OPERAND_COUNTS = {
        'mov': 2, 'add': 2, 'or': 2, 'and': 2, 'sub': 2, 'xor': 2, 'cmp': 2,
        'inc': 1, 'dec': 1, 'shl': 2, 'shr': 2, 'push': 1, 'pop': 1,
        'je': 1, 'jz': 1, 'jne': 1, 'jnz': 1, 'loop': 1, 'int': 1,
        'jmp': 1, 'call': 1, 'hlt': 0, 'ret': 0, 'nop': 0,
    }

    def instruction_size(self, instruction, tokens):
        """Return the byte size of an instruction without resolving label values."""
        if instruction not in self.OPERAND_COUNTS:
            raise self.error(f"Unknown instruction: {instruction}")
        expected = self.OPERAND_COUNTS[instruction]
        got = len(tokens) - 1
        if got != expected:
            raise self.error(
                f"{instruction.upper()} requires {expected} operand(s), got {got}"
            )

        if instruction == 'mov':
            dst_kind, dst_val = self.operand_kind(tokens[1].strip())
            src_kind, src_val = self.operand_kind(tokens[2].strip())
            if dst_kind == 'mem':
                extra = self.mem_extra_bytes(dst_val)
                return (2 if src_kind in ('reg8', 'reg16') else 4) + extra
            if dst_kind == 'reg8':
                return 2 + (self.mem_extra_bytes(src_val) if src_kind == 'mem' else 0)
            if dst_kind == 'reg16':
                if src_kind == 'reg16':
                    return 2
                if src_kind == 'mem':
                    return 2 + self.mem_extra_bytes(src_val)
                return 3
            raise self.error(f"Invalid MOV destination: {tokens[1].strip()}")
        elif instruction in ALU_OPS:
            dst_kind, dst_val = self.operand_kind(tokens[1].strip())
            src_kind, src_val = self.operand_kind(tokens[2].strip())
            if dst_kind == 'mem':
                extra = self.mem_extra_bytes(dst_val)
                return (2 if src_kind in ('reg8', 'reg16') else 4) + extra
            if dst_kind == 'reg8':
                if src_kind == 'reg8':
                    return 2
                if src_kind == 'mem':
                    return 2 + self.mem_extra_bytes(src_val)
                return 3  # 80 /reg_field ib
            if dst_kind == 'reg16':
                if src_kind == 'reg16':
                    return 2
                if src_kind == 'mem':
                    return 2 + self.mem_extra_bytes(src_val)
                return 4  # 81 /reg_field iw
            raise self.error(f"{instruction.upper()} requires a register or memory destination, got: {tokens[1].strip()}")
        elif instruction in ('inc', 'dec'):
            return 2 if self.is_register8(tokens[1].strip()) else 1
        elif instruction in ('shl', 'shr'):
            return 2
        elif instruction in ('push', 'pop'):
            return 1
        elif instruction in ('je', 'jz', 'jne', 'jnz', 'loop'):
            return 2
        elif instruction == 'int':
            return 2
        elif instruction in ('jmp', 'call'):
            return 3
        elif instruction in ('hlt', 'ret', 'nop'):
            return 1
        else:
            raise self.error(f"Unknown instruction: {instruction}")

    def strip_line(self, raw_line):
        """Remove comments/whitespace from a raw line. Returns '' if nothing left."""
        line = raw_line
        if ';' in line:
            line = line[:line.index(';')]
        return line.strip()

    EQU_RE = re.compile(r'^(\w+)\s+equ\s+(.+)$', re.IGNORECASE)
    DB_RE = re.compile(r'^db\s+(.*)$', re.IGNORECASE)

    def first_pass(self, asm_code):
        """Scan the source to record label/EQU values without emitting code."""
        self.labels = {}
        self.equs = {}
        self.pc = 0
        self.org = 0
        for line_no, raw_line in enumerate(asm_code.split('\n'), start=1):
            self.line_no = line_no
            line = self.strip_line(raw_line)
            if not line:
                continue

            label, rest = self.split_label(line)
            if label:
                self.labels[label] = self.pc

            rest = rest.strip()
            if not rest:
                continue

            equ_match = self.EQU_RE.match(rest)
            if equ_match:
                self.assemble_equ(equ_match.group(1), equ_match.group(2))
                continue

            db_match = self.DB_RE.match(rest)
            if db_match:
                operands = self.split_db_operands(db_match.group(1))
                self.pc += sum(self.db_operand_size(op) for op in operands)
                continue

            tokens = re.split(r'[\s,]+', rest)
            if not tokens or not tokens[0]:
                continue

            instruction = tokens[0].lower()
            if instruction == 'org':
                self.org = self.parse_number(tokens[1].strip())
                self.pc = self.org
            else:
                self.pc += self.instruction_size(instruction, tokens)
        self.line_no = 0

    def assemble_line(self, line):
        """Parse and assemble a single line."""
        line = self.strip_line(line)
        if not line:
            return

        # Strip any leading label (already resolved in the first pass)
        _, line = self.split_label(line)
        line = line.strip()
        if not line:
            return

        if self.EQU_RE.match(line):
            return  # Already resolved in first_pass; EQU emits no code.

        # DB takes raw text, since string literals may contain spaces/commas
        db_match = self.DB_RE.match(line)
        if db_match:
            self.assemble_db(db_match.group(1))
            return

        # Split by whitespace and commas
        tokens = re.split(r'[\s,]+', line)
        if not tokens or not tokens[0]:
            return

        instruction = tokens[0].lower()

        if instruction == 'mov':
            self.assemble_mov(tokens)
        elif instruction in ALU_OPS:
            self.assemble_alu(tokens, instruction)
        elif instruction == 'int':
            self.assemble_int(tokens)
        elif instruction == 'jmp':
            self.assemble_jmp(tokens)
        elif instruction == 'call':
            self.assemble_call(tokens)
        elif instruction == 'ret':
            self.assemble_ret(tokens)
        elif instruction == 'nop':
            self.assemble_nop(tokens)
        elif instruction == 'hlt':
            self.assemble_hlt(tokens)
        elif instruction == 'org':
            self.assemble_org(tokens)
        elif instruction == 'inc':
            self.assemble_inc(tokens)
        elif instruction == 'dec':
            self.assemble_dec(tokens)
        elif instruction == 'push':
            self.assemble_push(tokens)
        elif instruction == 'pop':
            self.assemble_pop(tokens)
        elif instruction in ('shl', 'shr'):
            self.assemble_shift(tokens, instruction)
        elif instruction in ('je', 'jz'):
            self.assemble_jcc(tokens, OPC_JE, instruction)
        elif instruction in ('jne', 'jnz'):
            self.assemble_jcc(tokens, OPC_JNE, instruction)
        elif instruction == 'loop':
            self.assemble_jcc(tokens, OPC_LOOP, instruction)
        else:
            raise self.error(f"Unknown instruction: {instruction}")

    def assemble(self, asm_code):
        """Assemble code from a string (two-pass: resolve labels, then emit)."""
        self.first_pass(asm_code)

        self.code = []
        self.pc = 0
        self.org = 0
        for line_no, line in enumerate(asm_code.split('\n'), start=1):
            self.line_no = line_no
            self.assemble_line(line)
        self.line_no = 0

    def get_binary(self):
        """Return assembled code as bytes."""
        return bytes(self.code)

    def get_hex_dump(self):
        """Return hex representation for inspection."""
        lines = []
        for i in range(0, len(self.code), 16):
            chunk = self.code[i:i+16]
            hex_str = ' '.join(f'{b:02X}' for b in chunk)
            ascii_str = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
            lines.append(f"{i:04X}: {hex_str:<48} {ascii_str}")
        return '\n'.join(lines)

    def get_bootloader_binary(self):
        """
        Return code padded to 512 bytes with boot signature (0xAA55) at end.
        Used for BIOS bootloader format.
        """
        code = self.get_binary()
        if len(code) > 510:
            raise ValueError(f"Code too large for bootloader: {len(code)} bytes (max 510)")

        # Pad with zeros to 510 bytes
        padded = code + bytes(510 - len(code))
        # Add boot signature
        bootloader = padded + bytes([0x55, 0xAA])
        return bootloader


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='x86-16 real mode assembler')
    parser.add_argument('input', nargs='?', help='Input assembly file (default: example)')
    parser.add_argument('-o', '--output', default='output.bin', help='Output binary file')
    parser.add_argument('-b', '--bootloader', action='store_true', help='Add bootloader padding and signature (512 bytes total)')
    parser.add_argument('--hex', action='store_true', help='Also print hex dump to stdout')

    args = parser.parse_args()

    # If no input file, use example
    if not args.input:
        # Example with ORG
        example_code = """
        org 0x7C00            ; Bootloader origin

        mov ax, 0x0E41        ; AH=0x0E (teletype), AL=0x41 ('A')
        int 0x10              ; BIOS video interrupt

        mov ax, 0x0E42        ; AL=0x42 ('B')
        int 0x10

        hlt                   ; Halt
        """
        asm = Assembler()
        asm.assemble(example_code)
    else:
        # Read from file
        with open(args.input, 'r') as f:
            code = f.read()
        asm = Assembler()
        try:
            asm.assemble(code)
        except AssemblerError as e:
            print(f"{args.input}: {e}", file=sys.stderr)
            sys.exit(1)

    if args.hex:
        print("Assembled code:")
        print(asm.get_hex_dump())
        print()

    # Save binary
    if args.bootloader:
        binary = asm.get_bootloader_binary()
        print(f"Total bytes (with bootloader padding): {len(binary)}")
    else:
        binary = asm.get_binary()
        print(f"Total bytes: {len(binary)}")

    with open(args.output, 'wb') as out_f:
        out_f.write(binary)
    print(f"Saved to {args.output}")
