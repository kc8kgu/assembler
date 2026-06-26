# x86-16 Assembler

A small two-pass assembler and matching disassembler for a subset of
16-bit real-mode x86, intended for experimenting with BIOS bootloaders
(e.g. under QEMU) rather than for production use.

## Usage

```sh
# Assemble a file to a flat binary
python assembler.py examples/print_string.asm -o output.bin

# Assemble with a 512-byte bootloader pad + 0x55AA signature
python assembler.py examples/example.asm -o boot.bin --bootloader

# Print a hex dump while assembling
python assembler.py examples/example.asm --hex

# Disassemble a binary back to source-like text
python disassembler.py output.bin --org 0x7C00
```

Run with no input file to assemble a small built-in example.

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
`[bp+0]`, since real 16-bit addressing has no mod=00 bp-without-displacement
form), and any of those with a `+`/`-` displacement, e.g. `[bx+4]`,
`[si-1]`, `[bp+label]`.

## Deliberate simplifications

- Displacements are always encoded as 16-bit (never the shorter 8-bit
  ModRM form). This keeps instruction *size* dependent only on operand
  syntax, not on a resolved value, which is what lets the first pass
  compute label addresses before it knows what those values are.
- An immediate written to a memory destination (`mov [bx], 5`, `add [bx], 5`)
  is always treated as 16-bit; there's no `byte`/`word` size-override syntax.
- Shifts only support a literal count of `1` (the `D0`/`D1` opcode form);
  multi-bit shifts (`C0`/`C1` + imm8) aren't implemented.
- `PUSH`/`POP` only support 16-bit registers.

## Known limitation: code/data disambiguation in the disassembler

The binary format has no section metadata — nothing marks where a `DB`
data block starts. If `db` bytes happen to follow code in the same file,
the disassembler may decode some of those bytes as if they were
instructions, since it has no way to know they're unreachable data. This
is why the examples that mix code and data (`examples/strings.asm`,
`examples/print_string.asm`) put a `jmp` over the data — that keeps a
*human* reader from running into it, but doesn't change what the
disassembler does, since it decodes byte-for-byte rather than following
control flow. See `tests/test_roundtrip.py` for a test that documents this
rather than asserting around it.

## Tests

```sh
python tests/run_tests.py              # golden-file checks against examples/
python -m unittest discover -s tests   # error-path + round-trip unit tests
python -m pyflakes assembler.py disassembler.py opcodes.py tests  # lint
python -m mypy assembler.py disassembler.py opcodes.py            # type check
```

`tests/run_tests.py --update` regenerates the golden files in
`tests/expected/` after an intentional behavior change. CI
(`.github/workflows/tests.yml`) runs all four of the above on Python 3.9
and 3.12.
