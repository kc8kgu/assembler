# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A small two-pass assembler and matching disassembler for a subset of 16-bit
real-mode x86, intended for experimenting with BIOS bootloaders (e.g. under
QEMU) rather than for production use.

## Commands

```sh
# Assemble a file to a flat binary
python assembler.py examples/print_string.asm -o output.bin

# Assemble with a 512-byte bootloader pad + 0x55AA signature
python assembler.py examples/example.asm -o boot.bin --bootloader

# Print a hex dump while assembling
python assembler.py examples/example.asm --hex

# Disassemble a binary back to source-like text
python disassembler.py output.bin --org 0x7C00

# Golden-file tests: assembles every examples/*.asm and diffs against tests/expected/*.bin
python tests/run_tests.py
python tests/run_tests.py --update     # regenerate golden files after an intentional behavior change

# Unit tests: error paths + assemble/disassemble round-trip
python -m unittest discover -s tests -p "test_*.py" -v

# Run a single unit test
python -m unittest tests.test_errors.TestErrors.test_jcc_offset_out_of_range -v

# Lint and type-check (also run in CI, see .github/workflows/tests.yml)
python -m pyflakes assembler.py disassembler.py opcodes.py tests
python -m mypy assembler.py disassembler.py opcodes.py
```

There is no build step or package manifest. The project itself is
dependency-free (stdlib only); `pyflakes` and `mypy` are only needed to run
the lint/type-check steps above locally.

## Architecture

Three top-level modules, deliberately split so the encoder and decoder can't
silently drift apart:

- **`opcodes.py`** — the single source of truth for register encodings,
  memory-base r/m codes, and opcode constants. Both `assembler.py` and
  `disassembler.py` import from here instead of each defining their own
  copies. When adding an instruction, add its constants/tables here first.
- **`assembler.py`** — `Assembler` class. Two-pass design:
  1. `first_pass()` scans the source once to resolve label addresses and
     `EQU` constants, using `instruction_size()` to compute each
     instruction's byte length *without* resolving any values (sizes must
     not depend on resolved label/immediate values, since those aren't all
     known yet — see "Sizing invariant" below).
  2. `assemble()` walks the source again calling `assemble_line()` /
     `assemble_*()` methods, which now have a complete label table and emit
     real bytes via `emit_byte()`/`emit_word()`.
  - `AssemblerError` (a `ValueError` subclass) carries the source line
    number; `self.line_no` is kept in sync during both passes specifically
    so error messages can report it.
  - ALU instructions (`ADD`/`OR`/`AND`/`SUB`/`XOR`/`CMP`) share one
    generic `assemble_alu()` implementation keyed by the `ALU_OPS` table in
    `opcodes.py`, mirroring how real x86 encodes this instruction family
    (opcode = `base | (d<<1) | w`).
- **`disassembler.py`** — `Disassembler` class. Decodes a flat binary back
  into assembly-like text, byte by byte, with no concept of code/data
  sections (see "Known limitation" below). Bootloader signature (`55 AA`)
  and trailing zero-padding are special-cased in `disassemble()` before the
  main `decode_range()` loop runs.

### Sizing invariant (read before touching memory-operand encoding)

`instruction_size()` (first pass) and the real `assemble_*()` emitters
(second pass) must agree on byte length for every instruction, but the first
pass cannot resolve forward-referenced labels yet. This is solved by a
deliberate constraint: **instruction size may depend only on operand
*syntax*, never on a resolved value.** Concretely:

- Memory displacements are always encoded as 16-bit (ModRM `mod=10`), never
  the shorter 8-bit form, so a mem operand's size depends only on whether
  the operand text contains a `+`/`-`, not on the displacement's value.
- An immediate written to a memory destination is always treated as
  16-bit (no `byte`/`word` size-override syntax).
- `mem_mod_rm()` / `mem_extra_bytes()` are pure syntax checks (no
  `resolve_immediate()` calls) and are safe to call from `instruction_size()`
  during the first pass.

If you add a new addressing form or operand type, make sure its size is
computable without resolving any symbol — otherwise label addresses computed
in the first pass will be wrong.

### Known limitation: code/data disambiguation in the disassembler

The binary format has no section metadata. If `db` bytes happen to follow
code in the same file, the disassembler may decode some of those bytes as
instructions, since it has no way to know they're unreachable data. This is
why examples that mix code and data (`examples/strings.asm`,
`examples/print_string.asm`) put a `jmp` over the data block — that protects
a human reader, not the disassembler, which decodes byte-for-byte regardless
of reachability. `tests/test_roundtrip.py` documents this rather than
asserting around it; don't try to "fix" round-trip tests that hit it by
restructuring the disassembler without addressing the root cause (no
section markers exist in the format at all).

## Instruction set

| Category | Instructions |
|---|---|
| Data movement | `MOV` (reg↔reg, reg↔imm, reg↔mem) |
| Arithmetic/logic | `ADD`, `SUB`, `AND`, `OR`, `XOR`, `CMP` (reg/imm/mem, same operand shapes as `MOV`) |
| Increment/shift | `INC`, `DEC`, `SHL`, `SHR` (shift amount must be `1`) |
| Stack | `PUSH`, `POP` (16-bit registers only) |
| Control flow | `JMP`, `JE`/`JZ`, `JNE`/`JNZ`, `LOOP`, `CALL`, `RET` |
| Misc | `INT`, `NOP`, `HLT` |
| Directives | `ORG`, `EQU`, `DB` (bytes and string literals), labels (`name:`) |

Registers: 16-bit `ax cx dx bx sp bp si di`; 8-bit `al cl dl bl ah ch dh bh`.

Memory operands: `[bx]`, `[si]`, `[di]`, `[bp]` (bare `[bp]` is encoded as
`[bp+0]` — real 16-bit addressing has no mod=00 bp-without-displacement
form), plus any of those with a `+`/`-` displacement, e.g. `[bx+4]`,
`[bp+label]`.

Adding a new mnemonic touches at minimum: `opcodes.py` (constants/tables),
`assembler.py` (an `assemble_*` method + a dispatch entry in `assemble_line`
+ an entry in `OPERAND_COUNTS` + a case in `instruction_size`), and
`disassembler.py` (a decode branch in `decode_range`). Add a case to
`tests/test_roundtrip.py`'s `CODE_ONLY_PROGRAM` to verify the assembler and
disassembler agree on the new encoding.
