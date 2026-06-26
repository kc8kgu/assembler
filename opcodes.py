#!/usr/bin/env python3
"""
Shared instruction-encoding tables for the x86-16 assembler/disassembler.
Both assembler.py and disassembler.py import from here so encoder and
decoder can't silently drift apart as instructions are added.
"""

# Register name -> encoding. AX=0, CX=1, DX=2, BX=3, SP=4, BP=5, SI=6, DI=7
REGS16 = {'ax': 0, 'cx': 1, 'dx': 2, 'bx': 3, 'sp': 4, 'bp': 5, 'si': 6, 'di': 7}
REGS8 = {'al': 0, 'cl': 1, 'dl': 2, 'bl': 3, 'ah': 4, 'ch': 5, 'dh': 6, 'bh': 7}

REGS16_INV = {v: k for k, v in REGS16.items()}
REGS8_INV = {v: k for k, v in REGS8.items()}

# r/m encodings for memory base registers. [bp] is special: mod=00/rm=110
# means "disp16, no base" in real 16-bit addressing, so a bare [bp] (no
# displacement) is encoded as [bp+0] (mod=10) rather than mod=00.
MEM_BASES = {'bx': 0b111, 'si': 0b100, 'di': 0b101, 'bp': 0b110}
MEM_BASES_INV = {v: k for k, v in MEM_BASES.items()}
MEM_BASES_NO_DISP = {'bx', 'si', 'di'}  # bases allowed with mod=00

# ALU-style ops (ADD/OR/AND/SUB/XOR/CMP) share one encoding family in real
# x86: opcode = base | (d << 1) | w, where d=1 means "reg is destination"
# and w=1 means 16-bit. reg_field is the ModRM.reg value used to select the
# op in the immediate-operand group opcodes (0x80/0x81).
ALU_OPS = {
    'add': {'base': 0x00, 'reg_field': 0b000},
    'or':  {'base': 0x08, 'reg_field': 0b001},
    'and': {'base': 0x20, 'reg_field': 0b100},
    'sub': {'base': 0x28, 'reg_field': 0b101},
    'xor': {'base': 0x30, 'reg_field': 0b110},
    'cmp': {'base': 0x38, 'reg_field': 0b111},
}
ALU_BASE_TO_NAME = {v['base']: k for k, v in ALU_OPS.items()}
ALU_REG_FIELD_TO_NAME = {v['reg_field']: k for k, v in ALU_OPS.items()}

OPC_ALU_RM8_IMM8 = 0x80
OPC_ALU_RM16_IMM16 = 0x81

# Shift-by-1 group (D0/D1, ModRM.reg selects the operation)
SHIFT_OPS = {'shl': 0b100, 'shr': 0b101}
SHIFT_OPS_INV = {v: k for k, v in SHIFT_OPS.items()}
OPC_SHIFT_RM8 = 0xD0
OPC_SHIFT_RM16 = 0xD1

OPC_MOV_RM8_R8 = 0x88
OPC_MOV_RM16_R16 = 0x89
OPC_MOV_R8_RM8 = 0x8A
OPC_MOV_R16_RM16 = 0x8B
OPC_MOV_RM16_IMM16 = 0xC7
OPC_MOV_R8_IMM8_BASE = 0xB0
OPC_MOV_R16_IMM16_BASE = 0xB8

OPC_INC16_BASE = 0x40
OPC_DEC16_BASE = 0x48
OPC_INCDEC_RM8 = 0xFE
OPC_PUSH_BASE = 0x50
OPC_POP_BASE = 0x58

OPC_JE = 0x74
OPC_JNE = 0x75
OPC_LOOP = 0xE2
OPC_CALL_REL16 = 0xE8
OPC_JMP_REL16 = 0xE9
OPC_RET = 0xC3
OPC_INT = 0xCD
OPC_NOP = 0x90
OPC_HLT = 0xF4
