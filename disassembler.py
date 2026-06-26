#!/usr/bin/env python3
"""
Disassembler for the x86-16 assembler in assembler.py.
Reconstructs assembly source from a flat binary (optionally a bootloader image).
"""

from opcodes import (
    ALU_BASE_TO_NAME, ALU_REG_FIELD_TO_NAME, MEM_BASES_INV,
    OPC_ALU_RM16_IMM16, OPC_ALU_RM8_IMM8, OPC_CALL_REL16, OPC_DEC16_BASE,
    OPC_HLT, OPC_INC16_BASE, OPC_INCDEC_RM8, OPC_INT, OPC_JE, OPC_JMP_REL16,
    OPC_JNE, OPC_LOOP, OPC_MOV_R16_RM16, OPC_MOV_R8_RM8,
    OPC_MOV_R16_IMM16_BASE, OPC_MOV_R8_IMM8_BASE, OPC_MOV_RM16_IMM16,
    OPC_MOV_RM16_R16, OPC_MOV_RM8_R8, OPC_NOP, OPC_POP_BASE, OPC_PUSH_BASE,
    OPC_RET, OPC_SHIFT_RM16, OPC_SHIFT_RM8, REGS16_INV, REGS8_INV,
    SHIFT_OPS_INV,
)


class Disassembler:
    def __init__(self, code, org=0, show_addr=False):
        self.code = code
        self.org = org
        self.show_addr = show_addr
        self.lines = []

    def fmt_imm(self, val, width=4):
        return f"0x{val:0{width}X}"

    def emit(self, line, addr=None):
        if self.show_addr and addr is not None:
            line = f"{addr:04X}: {line}"
        self.lines.append(line)

    def fmt_mem(self, rm):
        """Format a ModRM r/m field (mod=00, no displacement) as '[base]'."""
        return f"[{MEM_BASES_INV[rm]}]"

    def fmt_mem_disp(self, rm, disp):
        """Format a ModRM r/m field with a 16-bit displacement as '[base+disp]'."""
        base = MEM_BASES_INV[rm]
        if disp == 0:
            return f"[{base}]" if base != 'bp' else f"[{base}+0x0000]"
        sign = '+' if disp >= 0 else '-'
        return f"[{base}{sign}{self.fmt_imm(abs(disp))}]"

    def disassemble(self):
        code = self.code
        n = len(code)

        # Detect bootloader signature (55 AA) at the very end; it's decoded
        # like any other unrecognized bytes (db 0x55 'U' / db 0xAA), just
        # after the omitted zero padding rather than before it.
        end = n
        boot_sig = n >= 2 and code[-2] == 0x55 and code[-1] == 0xAA
        if boot_sig:
            end = n - 2

        # Strip trailing zero padding before the (now-known) end, but keep the
        # first zero byte of the run so it still shows up as a `db 0x00` line
        # (it may be a meaningful terminator, e.g. the NUL at the end of a
        # DB string, rather than pure bootloader filler).
        trimmed_end = end
        while trimmed_end > 0 and code[trimmed_end - 1] == 0x00:
            trimmed_end -= 1
        pad_len = end - trimmed_end
        if pad_len > 0:
            trimmed_end += 1
            pad_len -= 1
        end = trimmed_end

        if self.org:
            self.lines.append(f"org {self.fmt_imm(self.org)}")
            self.lines.append("")

        self.decode_range(code, 0, end)

        if pad_len:
            self.lines.append(f"; {pad_len} byte(s) of zero padding omitted")

        if boot_sig:
            self.decode_range(code, n - 2, n)

        return '\n'.join(self.lines)

    def decode_modrm_mem(self, code, i, end):
        """
        Decode a ModRM byte at code[i+1] whose r/m names a memory operand
        (mod=00 -> no displacement, mod=10 -> 16-bit displacement; mod=01,
        the 8-bit-displacement form, is never emitted by the assembler and
        isn't supported here).
        Returns (reg_field, operand_text, bytes_consumed) or None if the
        ModRM doesn't decode to a supported memory form.
        """
        modrm = code[i + 1]
        mod = (modrm >> 6) & 0x3
        reg_field = (modrm >> 3) & 0x7
        rm = modrm & 0x7
        if mod == 0b00 and rm in MEM_BASES_INV and rm != 0b110:
            return reg_field, self.fmt_mem(rm), 2
        if mod == 0b10 and rm in MEM_BASES_INV:
            if i + 4 > end:
                return None
            disp = code[i + 2] | (code[i + 3] << 8)
            if disp >= 0x8000:
                disp -= 0x10000
            return reg_field, self.fmt_mem_disp(rm, disp), 4
        return None

    def decode_range(self, code, i, end):
        """Decode bytes [i, end) of code, appending lines as we go."""
        while i < end:
            addr = self.org + i
            b = code[i]

            if 0xB8 <= b <= 0xBF:
                if i + 3 > end:
                    self.emit("; truncated MOV reg, imm16", addr)
                    break
                reg = b - OPC_MOV_R16_IMM16_BASE
                imm = code[i + 1] | (code[i + 2] << 8)
                self.emit(f"mov {REGS16_INV[reg]}, {self.fmt_imm(imm)}", addr)
                i += 3

            elif OPC_MOV_R8_IMM8_BASE <= b <= OPC_MOV_R8_IMM8_BASE + 7:
                if i + 2 > end:
                    self.emit("; truncated MOV reg8, imm8", addr)
                    break
                reg = b - OPC_MOV_R8_IMM8_BASE
                imm = code[i + 1]
                self.emit(f"mov {REGS8_INV[reg]}, {self.fmt_imm(imm, width=2)}", addr)
                i += 2

            elif b in (OPC_MOV_R16_RM16, OPC_MOV_R8_RM8):
                width16 = b == OPC_MOV_R16_RM16
                regs = REGS16_INV if width16 else REGS8_INV
                if i + 2 > end:
                    self.emit(f"; truncated MOV reg{16 if width16 else 8}, r/m", addr)
                    break
                modrm = code[i + 1]
                mod = (modrm >> 6) & 0x3
                dst_reg = (modrm >> 3) & 0x7
                rm = modrm & 0x7
                if mod == 0b11:
                    self.emit(f"mov {regs[dst_reg]}, {regs[rm]}", addr)
                    i += 2
                else:
                    decoded = self.decode_modrm_mem(code, i, end)
                    if decoded is None:
                        self.emit(f"; unsupported ModRM (mod={mod:02b}), raw byte db 0x{b:02X}", addr)
                        i += 1
                        continue
                    reg_field, mem_text, size = decoded
                    self.emit(f"mov {regs[reg_field]}, {mem_text}", addr)
                    i += size

            elif b in (OPC_MOV_RM16_R16, OPC_MOV_RM8_R8):
                width16 = b == OPC_MOV_RM16_R16
                regs = REGS16_INV if width16 else REGS8_INV
                if i + 2 > end:
                    self.emit(f"; truncated MOV m{16 if width16 else 8}, reg", addr)
                    break
                decoded = self.decode_modrm_mem(code, i, end)
                if decoded is None:
                    modrm = code[i + 1]
                    mod = (modrm >> 6) & 0x3
                    self.emit(f"; unsupported ModRM (mod={mod:02b}), raw byte db 0x{b:02X}", addr)
                    i += 1
                    continue
                reg_field, mem_text, size = decoded
                self.emit(f"mov {mem_text}, {regs[reg_field]}", addr)
                i += size

            elif b == OPC_MOV_RM16_IMM16:
                if i + 2 > end:
                    self.emit("; truncated MOV m16, imm16", addr)
                    break
                decoded = self.decode_modrm_mem(code, i, end)
                if decoded is None or decoded[0] != 0:
                    modrm = code[i + 1]
                    mod = (modrm >> 6) & 0x3
                    self.emit(f"; unsupported ModRM (mod={mod:02b}), raw byte db 0x{b:02X}", addr)
                    i += 1
                    continue
                _, mem_text, size = decoded
                if i + size + 2 > end:
                    self.emit("; truncated MOV m16, imm16", addr)
                    break
                imm = code[i + size] | (code[i + size + 1] << 8)
                self.emit(f"mov {mem_text}, {self.fmt_imm(imm)}", addr)
                i += size + 2

            elif (b & 0xFC) in ALU_BASE_TO_NAME:
                name = ALU_BASE_TO_NAME[b & 0xFC]
                suboffset = b & 0x03
                width16 = suboffset in (1, 3)
                reg_to_rm = suboffset in (2, 3)
                regs = REGS16_INV if width16 else REGS8_INV
                if i + 2 > end:
                    self.emit(f"; truncated {name.upper()}", addr)
                    break
                modrm = code[i + 1]
                mod = (modrm >> 6) & 0x3
                if mod == 0b11:
                    reg_field = (modrm >> 3) & 0x7
                    rm = modrm & 0x7
                    if reg_to_rm:
                        self.emit(f"{name} {regs[reg_field]}, {regs[rm]}", addr)
                    else:
                        self.emit(f"{name} {regs[rm]}, {regs[reg_field]}", addr)
                    i += 2
                else:
                    decoded = self.decode_modrm_mem(code, i, end)
                    if decoded is None:
                        self.emit(f"; unsupported ModRM (mod={mod:02b}), raw byte db 0x{b:02X}", addr)
                        i += 1
                        continue
                    reg_field, mem_text, size = decoded
                    if reg_to_rm:
                        self.emit(f"{name} {regs[reg_field]}, {mem_text}", addr)
                    else:
                        self.emit(f"{name} {mem_text}, {regs[reg_field]}", addr)
                    i += size

            elif b in (OPC_ALU_RM8_IMM8, OPC_ALU_RM16_IMM16):
                width16 = b == OPC_ALU_RM16_IMM16
                regs = REGS16_INV if width16 else REGS8_INV
                imm_size = 2 if width16 else 1
                if i + 2 > end:
                    self.emit(f"; truncated ALU reg{16 if width16 else 8}, imm", addr)
                    break
                modrm = code[i + 1]
                mod = (modrm >> 6) & 0x3
                reg_field = (modrm >> 3) & 0x7
                name = ALU_REG_FIELD_TO_NAME.get(reg_field)
                if name is None:
                    self.emit(f"; unsupported ALU reg_field={reg_field:03b}, raw byte db 0x{b:02X}", addr)
                    i += 1
                    continue
                if mod == 0b11:
                    rm = modrm & 0x7
                    if i + 2 + imm_size > end:
                        self.emit(f"; truncated {name.upper()} reg, imm", addr)
                        break
                    if width16:
                        imm = code[i + 2] | (code[i + 3] << 8)
                        self.emit(f"{name} {regs[rm]}, {self.fmt_imm(imm)}", addr)
                    else:
                        imm = code[i + 2]
                        self.emit(f"{name} {regs[rm]}, {self.fmt_imm(imm, width=2)}", addr)
                    i += 2 + imm_size
                else:
                    decoded = self.decode_modrm_mem(code, i, end)
                    if decoded is None or decoded[0] != reg_field:
                        self.emit(f"; unsupported ModRM (mod={mod:02b}), raw byte db 0x{b:02X}", addr)
                        i += 1
                        continue
                    _, mem_text, size = decoded
                    if not width16:
                        self.emit(f"; unsupported {name.upper()} mem, imm8 form, raw byte db 0x{b:02X}", addr)
                        i += 1
                        continue
                    if i + size + 2 > end:
                        self.emit(f"; truncated {name.upper()} mem, imm16", addr)
                        break
                    imm = code[i + size] | (code[i + size + 1] << 8)
                    self.emit(f"{name} {mem_text}, {self.fmt_imm(imm)}", addr)
                    i += size + 2

            elif b in (OPC_SHIFT_RM8, OPC_SHIFT_RM16):
                width16 = b == OPC_SHIFT_RM16
                regs = REGS16_INV if width16 else REGS8_INV
                if i + 2 > end:
                    self.emit("; truncated SHL/SHR", addr)
                    break
                modrm = code[i + 1]
                mod = (modrm >> 6) & 0x3
                reg_field = (modrm >> 3) & 0x7
                rm = modrm & 0x7
                name = SHIFT_OPS_INV.get(reg_field)
                if mod == 0b11 and name is not None:
                    self.emit(f"{name} {regs[rm]}, 1", addr)
                    i += 2
                else:
                    self.emit(f"; unsupported ModRM (mod={mod:02b}, reg={reg_field:03b}), raw byte db 0x{b:02X}", addr)
                    i += 1
                    continue

            elif 0x40 <= b <= 0x47:
                self.emit(f"inc {REGS16_INV[b - OPC_INC16_BASE]}", addr)
                i += 1

            elif 0x48 <= b <= 0x4F:
                self.emit(f"dec {REGS16_INV[b - OPC_DEC16_BASE]}", addr)
                i += 1

            elif OPC_PUSH_BASE <= b <= OPC_PUSH_BASE + 7:
                self.emit(f"push {REGS16_INV[b - OPC_PUSH_BASE]}", addr)
                i += 1

            elif OPC_POP_BASE <= b <= OPC_POP_BASE + 7:
                self.emit(f"pop {REGS16_INV[b - OPC_POP_BASE]}", addr)
                i += 1

            elif b == OPC_INCDEC_RM8:
                if i + 2 > end:
                    self.emit("; truncated INC/DEC reg8", addr)
                    break
                modrm = code[i + 1]
                mod = (modrm >> 6) & 0x3
                reg_field = (modrm >> 3) & 0x7
                rm = modrm & 0x7
                if mod == 0b11 and reg_field == 0:
                    self.emit(f"inc {REGS8_INV[rm]}", addr)
                    i += 2
                elif mod == 0b11 and reg_field == 1:
                    self.emit(f"dec {REGS8_INV[rm]}", addr)
                    i += 2
                else:
                    self.emit(f"; unsupported ModRM (mod={mod:02b}, reg={reg_field:03b}), raw byte db 0x{b:02X}", addr)
                    i += 1
                    continue

            elif b in (OPC_JE, OPC_JNE, OPC_LOOP):
                if i + 2 > end:
                    self.emit("; truncated Jcc/LOOP", addr)
                    break
                rel = code[i + 1]
                if rel >= 0x80:
                    rel -= 0x100
                target = addr + 2 + rel
                mnemonic = {OPC_JE: 'je', OPC_JNE: 'jne', OPC_LOOP: 'loop'}[b]
                self.emit(f"{mnemonic} {self.fmt_imm(target & 0xFFFF)}", addr)
                i += 2

            elif b == OPC_INT:
                if i + 2 > end:
                    self.emit("; truncated INT", addr)
                    break
                imm = code[i + 1]
                self.emit(f"int {self.fmt_imm(imm, width=2)}", addr)
                i += 2

            elif b in (OPC_JMP_REL16, OPC_CALL_REL16):
                if i + 3 > end:
                    self.emit("; truncated JMP/CALL", addr)
                    break
                rel = code[i + 1] | (code[i + 2] << 8)
                if rel >= 0x8000:
                    rel -= 0x10000
                target = addr + 3 + rel
                mnemonic = 'jmp' if b == OPC_JMP_REL16 else 'call'
                self.emit(f"{mnemonic} {self.fmt_imm(target & 0xFFFF)}", addr)
                i += 3

            elif b == OPC_RET:
                self.emit("ret", addr)
                i += 1

            elif b == OPC_NOP:
                self.emit("nop", addr)
                i += 1

            elif b == OPC_HLT:
                self.emit("hlt", addr)
                i += 1

            else:
                comment = f"'{chr(b)}'" if 32 <= b < 127 else 'unknown opcode'
                self.emit(f"db 0x{b:02X}  ; {comment}", addr)
                i += 1


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Disassembler for the x86-16 assembler')
    parser.add_argument('input', help='Input binary file')
    parser.add_argument('-o', '--output', help='Output assembly file (default: stdout)')
    parser.add_argument('--org', default='0x0', help='Origin address to assume (default: 0x0)')
    parser.set_defaults(addr=True)
    parser.add_argument('--no-addr', dest='addr', action='store_false', help='Do not prefix each disassembled instruction with its address')

    args = parser.parse_args()

    with open(args.input, 'rb') as f:
        code = f.read()

    org = int(args.org, 16) if args.org.lower().startswith('0x') else int(args.org)

    disasm = Disassembler(code, org=org, show_addr=args.addr)
    result = disasm.disassemble()

    if args.output:
        with open(args.output, 'w') as out_f:
            out_f.write(result + '\n')
        print(f"Saved to {args.output}")
    else:
        print(result)
